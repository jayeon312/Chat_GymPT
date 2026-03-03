import requests
import os
import time
from flask_cors import CORS
from flask import Flask, jsonify, session, request, render_template, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
from flask_bcrypt import Bcrypt
from datetime import datetime, timedelta
import sqlalchemy
from functools import wraps
import pathlib
 
# 환경변수(.env) 로드 (설치되어 있으면 자동 로드)
try:
    from dotenv import load_dotenv  # type: ignore
    # 현재 파일 기준으로 .env를 명시적으로 로드 (작업 디렉토리와 무관)
    BASE_DIR = pathlib.Path(__file__).resolve().parent
    load_dotenv(dotenv_path=BASE_DIR / ".env")
except Exception:
    pass

# Flask app initialization
app = Flask(__name__)

# CORS 설정: 모든 도메인에서의 API 요청을 허용합니다.
# (주의: 실제 서비스에서는 특정 도메인만 허용하도록 변경해야 합니다.)
CORS(app, supports_credentials=True)

# Configuration
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///chatgympt.db'
# 비밀키는 환경변수로 관리 (없으면 개발용 기본값 사용)
app.config['SECRET_KEY'] = os.environ.get('FLASK_SECRET_KEY', 'dev-secret-change-me')

# Extensions
db = SQLAlchemy(app)
bcrypt = Bcrypt(app)

# HTML 페이지 캐시 비활성화 (옛 템플릿 잔상 방지)
@app.after_request
def add_no_cache_headers(response):
    content_type = response.headers.get('Content-Type', '')
    if 'text/html' in content_type:
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
    return response

# OpenAI API 설정
OPENAI_API_ENDPOINT = "https://api.openai.com/v1/chat/completions"
# 환경변수 우선, 없으면 아래 하드코드 값 사용 (제출 전 비우세요)
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY") or "API를 입력하세요."


# Database models
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    # Account info
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)

    # Basic profile info
    name = db.Column(db.String(100), nullable=False)
    age = db.Column(db.Integer, nullable=False)
    gender = db.Column(db.String(10), nullable=False)
    height_cm = db.Column(db.Float, nullable=False)
    weight_kg = db.Column(db.Float, nullable=False)

    # Detailed profile (optional initially)
    skeletal_muscle_mass = db.Column(db.Float, nullable=True)
    body_fat_mass = db.Column(db.Float, nullable=True)
    medical_conditions = db.Column(db.Text, nullable=True)

    # Onboarding completion flag
    is_detailed_profile_complete = db.Column(db.Boolean, default=False, nullable=False)


class WorkoutLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())

    recommended_routine = db.Column(db.Text, nullable=True)  # AI 추천일 때만 사용

    user_feedback = db.Column(db.Text, nullable=True)
    
    is_manual_log = db.Column(db.Boolean, default=False, nullable=False)  # 사용자가 직접 기록한 것인지


# Login required decorator (API용)
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({'success': False, 'message': '로그인이 필요합니다.'}), 401
        return f(*args, **kwargs)
    return decorated_function

# Login required decorator (페이지용)
def login_required_page(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login_page'))
        # 세션에 저장된 사용자 ID가 실제로 존재하는지 확인
        try:
            user_id = session.get('user_id')
            if user_id is None:
                session.clear()
                return redirect(url_for('login_page'))
            user_exists = User.query.get(user_id)
            if user_exists is None:
                # 삭제되었거나 무효한 세션인 경우 정리 후 로그인으로 이동
                session.clear()
                return redirect(url_for('login_page'))
        except Exception:
            # 예외 상황에서도 세션을 초기화하고 로그인으로 이동
            session.clear()
            return redirect(url_for('login_page'))
        return f(*args, **kwargs)
    return decorated_function


# ============================================
# 페이지 라우트 (HTML 렌더링)
# ============================================

# 루트 페이지 - 로그인 페이지로 리다이렉트
@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard_page'))
    return redirect(url_for('login_page'))


# 로그인 페이지
@app.route('/login', methods=['GET'])
def login_page():
    if 'user_id' in session:
        return redirect(url_for('dashboard_page'))
    return render_template('login.html')


# 회원가입 페이지
@app.route('/register', methods=['GET'])
def register_page():
    if 'user_id' in session:
        return redirect(url_for('dashboard_page'))
    return render_template('register.html')


# 대시보드 페이지
@app.route('/dashboard', methods=['GET'])
@login_required_page
def dashboard_page():
    user = User.query.get(session['user_id'])
    return render_template('dashboard.html', username=user.username)


# 채팅 페이지
@app.route('/chat', methods=['GET'])
@login_required_page
def chat_page():
    user = User.query.get(session['user_id'])
    return render_template('chat.html', username=user.username)


# 프로필 페이지
@app.route('/profile', methods=['GET'])
@login_required_page
def profile_page():
    return render_template('profile_details.html')


# ============================================
# API 라우트 (JSON 응답)
# ============================================

# 회원가입 API ( '/api/register' )
@app.route('/api/register', methods=['POST'])
def api_register():
    data = request.get_json()  # JSON 데이터 받기
    username = data.get('username')
    password = data.get('password')
    email = data.get('email')
    name = data.get('name')
    age = data.get('age')
    gender = data.get('gender')
    height_cm = data.get('height_cm')
    weight_kg = data.get('weight_kg')

    if not all([username, password, email, name, age, gender, height_cm, weight_kg]):
        return jsonify({'success': False, 'message': '모든 필드를 채워주세요.'}), 400

    existing_user = User.query.filter_by(username=username).first()
    if existing_user:
        return jsonify({'success': False, 'message': '이미 존재하는 사용자 이름입니다.'}), 409

    try:
        hashed_password = bcrypt.generate_password_hash(password).decode('utf-8')
        new_user = User(
            username=username,
            password_hash=hashed_password,
            email=email,
            name=name,
            age=age,
            gender=gender,
            height_cm=height_cm,
            weight_kg=weight_kg
        )
        db.session.add(new_user)
        db.session.commit()
        return jsonify({'success': True, 'message': '회원가입 성공!'}), 201
    except sqlalchemy.exc.IntegrityError:
        db.session.rollback()
        return jsonify({'success': False, 'message': '데이터베이스 오류: 사용자 이름 또는 이메일 중복.'}), 500
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'회원가입 실패: {str(e)}'}), 500


# 로그인 API ( '/api/login' )
@app.route('/api/login', methods=['POST'])
def api_login():
    data = request.get_json()  # JSON 데이터 받기
    username = data.get('username')
    password = data.get('password')

    user = User.query.filter_by(username=username).first()
    if user and bcrypt.check_password_hash(user.password_hash, password):
        session['user_id'] = user.id
        session['username'] = user.username  # 프론트엔드 분리 시, 이 session 값은 백엔드에서만 사용되고, 프론트엔드에는 별도 토큰/세션이 필요할 수 있습니다.
                                             # 여기서는 일단 백엔드 세션 유지를 가정합니다.
        
        is_detailed_profile_complete = (
            user.skeletal_muscle_mass is not None and
            user.body_fat_mass is not None and
            user.medical_conditions is not None
        )
        return jsonify({
            'success': True, 
            'message': '로그인 성공!',
            'user_id': user.id,
            'username': user.username,
            'is_detailed_profile_complete': is_detailed_profile_complete
        })
    else:
        return jsonify({'success': False, 'message': '아이디 또는 비밀번호가 잘못되었습니다.'}), 401


# 로그아웃 (페이지용)
@app.route('/logout', methods=['GET'])
@login_required_page
def logout_page():
    session.pop('user_id', None)
    session.pop('username', None)
    return redirect(url_for('login_page'))


# 로그아웃 API ( '/api/logout' )
@app.route('/api/logout', methods=['POST'])
@login_required
def api_logout():
    session.pop('user_id', None)
    session.pop('username', None)
    return jsonify({'success': True, 'message': '로그아웃 되었습니다.'})


# 상세 프로필 조회 API ( '/api/profile-details' GET )
@app.route('/api/profile-details', methods=['GET'])
@login_required
def api_profile_details():
    user_id = session['user_id']
    user = User.query.get(user_id)
    if not user:
        return jsonify({'success': False, 'message': '사용자를 찾을 수 없습니다.'}), 404

    # BMI 계산
    bmi = 0
    bmi_level = "정보 없음"
    if user.height_cm and user.weight_kg:
        height_m = user.height_cm / 100
        if height_m > 0:
            bmi = user.weight_kg / (height_m ** 2)
            if bmi < 18.5:
                bmi_level = "저체중"
            elif 18.5 <= bmi < 23:
                bmi_level = "정상"
            elif 23 <= bmi < 25:
                bmi_level = "과체중"
            elif 25 <= bmi < 30:
                bmi_level = "비만"
            else:
                bmi_level = "고도 비만"

    return jsonify({
        'success': True,
        'user_id': user.id,
        'username': user.username,
        'name': user.name,
        'email': user.email,
        'age': user.age,
        'gender': user.gender,
        'height_cm': user.height_cm,
        'weight_kg': user.weight_kg,
        'skeletal_muscle_mass': user.skeletal_muscle_mass,
        'body_fat_mass': user.body_fat_mass,
        'medical_conditions': user.medical_conditions,
        'bmi': round(bmi, 1),
        'bmi_level': bmi_level,
        'is_detailed_profile_complete': (
            user.skeletal_muscle_mass is not None and
            user.body_fat_mass is not None and
            user.medical_conditions is not None
        )
    })


# 상세 프로필 업데이트 API ( '/api/profile-details' POST )
@app.route('/api/profile-details', methods=['POST'])
@login_required
def api_update_profile():
    user_id = session['user_id']
    user = User.query.get(user_id)
    if not user:
        return jsonify({'success': False, 'message': '사용자를 찾을 수 없습니다.'}), 404

    data = request.get_json()
    user.skeletal_muscle_mass = data.get('skeletal_muscle_mass')
    user.body_fat_mass = data.get('body_fat_mass')
    user.medical_conditions = data.get('medical_conditions')

    # 상세 프로필 완료 플래그 업데이트
    user.is_detailed_profile_complete = (
        user.skeletal_muscle_mass is not None and
        user.body_fat_mass is not None and
        user.medical_conditions is not None
    )

    try:
        db.session.commit()
        return jsonify({'success': True, 'message': '프로필이 성공적으로 업데이트되었습니다.'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'프로필 업데이트 실패: {str(e)}'}), 500


# 대시보드 데이터 API ( '/api/dashboard' )
@app.route('/api/dashboard', methods=['GET'])
@login_required
def api_dashboard():
    user_id = session['user_id']
    user = User.query.get(user_id)
    if not user:
        return jsonify({'success': False, 'message': '사용자를 찾을 수 없습니다.'}), 404

    # 주간 운동 기록 데이터
    seven_days_ago = datetime.now() - timedelta(days=7)
    logs = db.session.query(
        db.func.date(WorkoutLog.created_at).label('date'),
        db.func.count(WorkoutLog.id).label('count')
    ).filter(
        WorkoutLog.user_id == user_id,
        WorkoutLog.created_at >= seven_days_ago,
        WorkoutLog.is_manual_log == True  # 버튼으로 추가된 기록만 집계
    ).group_by(
        db.func.date(WorkoutLog.created_at)
    ).order_by(
        db.func.date(WorkoutLog.created_at)
    ).all()

    labels = [(datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d') for i in range(6, -1, -1)]
    data_map = {str(log.date): log.count for log in logs}
    workout_counts = [data_map.get(label, 0) for label in labels]

    # 오늘 러닝 기록 여부 확인
    today = datetime.now().date()
    today_log = WorkoutLog.query.filter(
        WorkoutLog.user_id == user_id,
        db.func.date(WorkoutLog.created_at) == today,
        WorkoutLog.is_manual_log == True  # 버튼 기록만 '오늘 기록'으로 인정
    ).first()
    has_today_log = today_log is not None

    return jsonify({
        'success': True,
        'user_info': {
            'username': user.username,
            'name': user.name,
        },
        'weekly_workout_labels': labels,
        'weekly_workout_data': workout_counts,
        'has_today_log': has_today_log,
        # 호환용 필드 (프론트에서 짧은 키를 기대하는 경우 대비)
        'labels': labels,
        'data': workout_counts,
        'today_has_log': has_today_log
    })


# 러닝 기록 추가 API ( '/api/workout-log' )
@app.route('/api/workout-log', methods=['POST'])
@login_required
def api_add_workout_log():
    user_id = session['user_id']
    user = User.query.get(user_id)
    if not user:
        return jsonify({'success': False, 'message': '사용자를 찾을 수 없습니다.'}), 404

    # 오늘 이미 기록했는지 확인
    today = datetime.now().date()
    today_log = WorkoutLog.query.filter(
        WorkoutLog.user_id == user_id,
        db.func.date(WorkoutLog.created_at) == today
    ).first()

    if today_log:
        return jsonify({'success': False, 'message': '오늘은 이미 러닝 기록이 있습니다.'}), 400

    try:
        new_log = WorkoutLog(
            user_id=user_id,
            recommended_routine="",  # 사용자가 직접 기록한 경우 빈 문자열
            user_feedback=None,
            is_manual_log=True,
            created_at=datetime.now()
        )
        db.session.add(new_log)
        db.session.commit()
        return jsonify({'success': True, 'message': '러닝 기록이 추가되었습니다!'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'기록 추가 실패: {str(e)}'}), 500




# ------------------------------
# LLM-based Running Recommendation (Step 4)
# ------------------------------

# LLM 호출 함수 (GPT-3.5-Turbo 연동)
def call_llm(smart_prompt, max_retries=3):
    if not OPENAI_API_KEY:
        print("ERROR: OpenAI API 키가 설정되지 않았습니다.")
        return "LLM API 키가 설정되지 않았습니다. 관리자에게 문의하세요."
        
    headers = {
        "Authorization": f"Bearer {OPENAI_API_KEY}",
        "Content-Type": "application/json"
    }
    data = {
        "model": "gpt-3.5-turbo",  # GPT-3.5-Turbo 모델
        "messages": [{"role": "user", "content": smart_prompt}],
        "max_tokens": 500,  # 최대 응답 토큰 수 (조절 가능)
        "temperature": 0.7  # 창의성 조절 (0.0은 보수적, 1.0은 창의적)
    }
    
    # 재시도 로직
    for attempt in range(max_retries):
        try:
            response = requests.post(OPENAI_API_ENDPOINT, headers=headers, json=data)
            
            # 429 에러 (요청 한도 초과) 처리
            if response.status_code == 429:
                error_data = response.json() if response.content else {}
                error_message = error_data.get('error', {}).get('message', '요청 한도 초과')
                
                if attempt < max_retries - 1:
                    # 재시도 전 대기 (지수 백오프)
                    wait_time = (2 ** attempt) * 2  # 2초, 4초, 8초
                    print(f"429 에러 발생. {wait_time}초 후 재시도... (시도 {attempt + 1}/{max_retries})")
                    time.sleep(wait_time)
                    continue
                else:
                    return "죄송합니다. 현재 API 요청 한도가 초과되었습니다. 잠시 후 다시 시도해주세요. (오류: 요청 한도 초과)"
            
            response.raise_for_status()  # HTTP 오류 발생 시 예외 throw
            
            llm_response_text = response.json()['choices'][0]['message']['content']
            return llm_response_text
            
        except requests.exceptions.HTTPError as e:
            if hasattr(e, 'response') and e.response is not None:
                if e.response.status_code == 429:
                    if attempt < max_retries - 1:
                        wait_time = (2 ** attempt) * 2
                        print(f"429 에러 발생. {wait_time}초 후 재시도... (시도 {attempt + 1}/{max_retries})")
                        time.sleep(wait_time)
                        continue
                    else:
                        return "죄송합니다. 현재 API 요청 한도가 초과되었습니다. 잠시 후 다시 시도해주세요."
                else:
                    print(f"LLM API HTTP 오류: {e} (상태 코드: {e.response.status_code})")
                    error_data = e.response.json() if e.response.content else {}
                    error_message = error_data.get('error', {}).get('message', str(e))
                    return f"죄송합니다, AI 트레이너 연결에 실패했습니다. (오류: {error_message})"
            else:
                return f"죄송합니다, AI 트레이너 연결에 실패했습니다. (오류: {str(e)})"
                
        except requests.exceptions.RequestException as e:
            print(f"LLM API 호출 오류: {e}")
            if attempt < max_retries - 1:
                wait_time = (2 ** attempt) * 2
                print(f"네트워크 오류 발생. {wait_time}초 후 재시도... (시도 {attempt + 1}/{max_retries})")
                time.sleep(wait_time)
                continue
            else:
                return "죄송합니다, 네트워크 연결에 문제가 발생했습니다. 잠시 후 다시 시도해주세요."
                
        except (KeyError, IndexError) as e:
            try:
                error_response = response.json()
                print(f"LLM 응답 파싱 오류: {error_response}")
            except:
                print(f"LLM 응답 파싱 오류: {e}")
            return "죄송합니다, AI 트레이너의 응답을 이해할 수 없습니다."
    
    return "죄송합니다, 여러 번 시도했지만 연결에 실패했습니다. 잠시 후 다시 시도해주세요."


# 채팅 API ( '/api/chat' )
@app.route('/api/chat', methods=['POST'])
@login_required
def api_chat():
    user_id = session['user_id']
    user_message = request.json.get('message')

    if not user_message:
        return jsonify({"success": False, "message": "메시지가 없습니다."}), 400

    # "시작하기" 등 시작 트리거 처리: 오늘 러닝 여부 먼저 묻기
    normalized = str(user_message).strip().lower()
    # 넓은 매칭: 포함/동의어/명령/일반 인사 모두 허용
    start_triggers = {"start", "/start", "시작", "시작하기"}
    greeting_triggers = {
        "안녕", "안녕하세요", "하이", "hello", "hi", "hey",
        "도와줘", "도움", "help", "헬프", "문의", "물어볼게"
    }
    trigger_detected = any(
        phrase in normalized for phrase in list(start_triggers) + list(greeting_triggers)
    )
    # 아주 짧은 길이의 첫 멘트(예: '안녕', '시작')도 시작으로 간주
    if not trigger_detected and len(normalized) <= 8:
        trigger_detected = any(word in normalized for word in ["시작", "start", "안녕", "hi", "hello"])
    # 첫 대화(로그 없음)에서도 시작 질문 유도
    if trigger_detected or WorkoutLog.query.filter_by(user_id=user_id).count() == 0:
        today = datetime.now().date()
        today_log = WorkoutLog.query.filter(
            WorkoutLog.user_id == user_id,
            db.func.date(WorkoutLog.created_at) == today
        ).first()
        if today_log:
            reply = (
                "오늘 러닝 기록이 이미 있습니다! 오늘 세션은 어땠나요? "
                "힘들었던 점이나 통증/불편함이 있었다면 알려주세요. "
                "다음 추천에 반영하겠습니다."
            )
        else:
            reply = (
                "오늘 러닝 하셨나요? 예/아니오로 답해 주세요. "
                "만약 했다면 대략적인 시간·거리·페이스(혹은 느낌, RPE)도 알려주시면 좋아요."
            )
        return jsonify({'success': True, 'reply': reply})

    user_data = User.query.get(user_id)
    recent_logs = WorkoutLog.query.filter_by(user_id=user_id).order_by(WorkoutLog.created_at.desc()).limit(5).all()
    has_any_logs = len(recent_logs) > 0
    today = datetime.now().date()
    has_today_log = WorkoutLog.query.filter(
        WorkoutLog.user_id == user_id,
        db.func.date(WorkoutLog.created_at) == today
    ).first() is not None

    user_profile = f"""
    - 이름: {user_data.name}
    - 나이: {user_data.age}
    - 성별: {user_data.gender}
    - 키/몸무게: {user_data.height_cm}cm / {user_data.weight_kg}kg
    - 골격근량: {user_data.skeletal_muscle_mass or '입력 안 함'}
    - 체지방률: {user_data.body_fat_mass or '입력 안 함'}
    - 지병 (중요): {user_data.medical_conditions or '없음'}
    """
    
    log_summary = "\n".join(
        [f"- {log.created_at.strftime('%Y-%m-%d %H:%M')}: 추천({log.recommended_routine}), 피드백({log.user_feedback or '없음'})" for log in recent_logs]
    )
    
    smart_prompt = f"""
    당신은 'Chat GymPT'라는 이름의 전문 러닝 코치(AI)입니다.
    사용자에게 안전하고 맞춤화된 '러닝' 루틴을 추천해야 합니다.
    사용자는 러닝 초보자에 가깝다고 가정하고, 과부하를 피하는 보수적 접근을 우선하세요.
    
    [대화 컨텍스트]
    - 최근 대화/기록 존재 여부: {"있음" if has_any_logs else "없음"}
    - 오늘 러닝 기록 존재 여부: {"있음" if has_today_log else "없음"}
    - 사용자의 현재 입력은 인사/시작일 수 있습니다.
    
    [사용자 프로필]
    {user_profile}
    
    [최근 운동 기록 (최신순)]
    {log_summary if log_summary else '기록 없음.'}
    
    [사용자의 현재 메시지]
    "{user_message}"
    
    [당신의 임무]
    1. 사용자의 메시지에 친절하게 답변하세요.
    2. 사용자의 프로필(특히 '지병')과 최근 피드백을 반드시 고려해, 초보자 기준으로 안전하고 맞춤화된 러닝 루틴을 제시하세요.
    3. 다음 원칙을 우선 적용하세요:
       - 점진적 과부하(주간 총량/강도 5~10% 이내 증가)
       - 워크–런(걷기+가볍게 뛰기) 또는 아주 느린 이지 페이스부터 시작
       - RPE 3~5 또는 대화 가능 페이스 유지, 휴식일 포함
       - 부상 예방: 통증/이상 징후 시 즉시 중단 및 대체 활동 제안
       - 준비운동/마무리 스트레칭 간단 가이드 포함
    4. 대화의 시작이거나(최근 기록이 없거나, 인사/시작 메시지인 경우) 먼저 다음을 '첫 문장'으로 물어보세요:
       - 오늘 러닝 하셨나요? (예/아니오)
       - 했다면 대략적인 시간·거리·페이스 또는 느낌(RPE)을 간단히 말씀해 주세요.
       - 이미 오늘 기록이 있다면, 오늘 세션의 느낌/불편함/통증 여부를 먼저 물어보세요.
    5. 이후 주당 횟수, 1회 세션 구조(워밍업/본운동/쿨다운), 시간/거리/페이스를 구체적으로 제시하세요.
    6. 왜 그렇게 추천했는지 한두 문장으로 이유를 덧붙이세요.
    """

    llm_response = call_llm(smart_prompt)
    
    try:
        new_log = WorkoutLog(
            user_id=user_id,
            recommended_routine=llm_response,
            user_feedback=user_message,
            is_manual_log=False,  # AI 추천으로 생성된 기록
            created_at=datetime.now()
        )
        db.session.add(new_log)
        db.session.commit()
    except Exception as e:
        print(f"WorkoutLog 저장 오류: {e}")
        
    return jsonify({'success': True, 'reply': llm_response})

if __name__ == '__main__':
    with app.app_context():
        # 기존 테이블 마이그레이션
        try:
            inspector = sqlalchemy.inspect(db.engine)
            if 'workout_log' in inspector.get_table_names():
                columns = [col['name'] for col in inspector.get_columns('workout_log')]
                
                # is_manual_log 컬럼이 없으면 추가
                if 'is_manual_log' not in columns:
                    print("데이터베이스 마이그레이션 중: is_manual_log 컬럼 추가...")
                    with db.engine.connect() as conn:
                        conn.execute(sqlalchemy.text("ALTER TABLE workout_log ADD COLUMN is_manual_log BOOLEAN DEFAULT 0 NOT NULL"))
                        conn.commit()
                    print("마이그레이션 완료!")
                
                # recommended_routine이 NOT NULL인지 확인하고 수정
                # SQLite는 NOT NULL 제약조건을 직접 제거할 수 없으므로, 
                # 기존 데이터를 백업하고 workout_log 테이블만 재생성
                recommended_routine_col = next((col for col in inspector.get_columns('workout_log') if col['name'] == 'recommended_routine'), None)
                if recommended_routine_col and not recommended_routine_col.get('nullable', True):
                    print("데이터베이스 마이그레이션 중: workout_log 테이블 재생성 (recommended_routine을 nullable로 변경)...")
                    # 기존 데이터 백업
                    with db.engine.connect() as conn:
                        result = conn.execute(sqlalchemy.text("SELECT * FROM workout_log"))
                        old_data = result.fetchall()
                        old_columns = [col['name'] for col in inspector.get_columns('workout_log')]
                    
                    # workout_log 테이블만 삭제 및 재생성
                    with db.engine.connect() as conn:
                        conn.execute(sqlalchemy.text("DROP TABLE IF EXISTS workout_log"))
                        conn.commit()
                    
                    db.create_all()  # workout_log 테이블 재생성
                    
                    # 데이터 복원 (recommended_routine이 None이면 빈 문자열로)
                    if old_data:
                        for row in old_data:
                            row_dict = dict(zip(old_columns, row))
                            # recommended_routine 처리
                            if row_dict.get('recommended_routine') is None:
                                row_dict['recommended_routine'] = ""
                            # is_manual_log가 없으면 기본값 설정
                            if 'is_manual_log' not in row_dict:
                                row_dict['is_manual_log'] = False
                            
                            new_log = WorkoutLog(
                                user_id=row_dict.get('user_id'),
                                created_at=row_dict.get('created_at'),
                                recommended_routine=row_dict.get('recommended_routine', ''),
                                user_feedback=row_dict.get('user_feedback'),
                                is_manual_log=row_dict.get('is_manual_log', False)
                            )
                            db.session.add(new_log)
                        db.session.commit()
                    print("마이그레이션 완료!")
        except Exception as e:
            print(f"마이그레이션 확인 중 오류 (무시 가능): {e}")
            import traceback
            traceback.print_exc()
        
        db.create_all()  # 데이터베이스 초기화 및 테이블 생성은 한 번만 실행되도록 유지
    print("\n" + "="*50)
    print("Chat GymPT 서버가 시작됩니다!")
    print("="*50)
    print("접속 URL: http://localhost:5000")
    print("또는: http://127.0.0.1:5000")
    print("="*50 + "\n")
    app.run(debug=True, host='0.0.0.0', port=5000)  # 외부 접속 허용 (프론트엔드 분리 시 필요)

