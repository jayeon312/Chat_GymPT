# Chat GymPT 프로젝트 구현 정리

## 📋 프로젝트 개요
AI 기반 러닝 코치 웹 애플리케이션으로, 사용자 프로필을 기반으로 맞춤형 러닝 루틴을 추천하는 서비스입니다.

---

## 📁 프로젝트 구조

```
Chat_GymPT/
├── app.py                    # 메인 Flask 애플리케이션
├── requirements.txt          # Python 패키지 의존성
├── .gitignore               # Git 제외 파일 목록
├── instance/
│   └── chatgympt.db         # SQLite 데이터베이스
└── templates/               # HTML 템플릿
   **Chat GymPT — 프로젝트 구조 및 로직 정리**

   **프로젝트 개요**:
   - **설명**: 사용자 프로필(기본/상세)과 운동 기록을 바탕으로 GPT 모델을 호출해 맞춤형 러닝 루틴을 추천하는 Flask 기반 웹 애플리케이션입니다.

   **프로젝트 구조 (주요 파일)**:
   - **`app.py`**: 애플리케이션 진입점, 라우트(페이지 + API), DB 모델, LLM 호출 로직, 간단한 마이그레이션 스크립트 포함
   - **`requirements.txt`**: Python 의존성(Flask, SQLAlchemy, Flask-Bcrypt 등)
   - **`instance/`**: 런타임 SQLite DB(`chatgympt.db`)가 위치할 수 있는 디렉터리
   - **`templates/`**: HTML 템플릿
      - `login.html`, `register.html`, `dashboard.html`, `chat.html`, `profile_details.html`
   - **`static/`**: 정적 자원(이미지, CSS, JS)을 보관(예: `static/img/*`)

   **전체 동작 흐름 (간단한 시퀀스)**:
   - 사용자가 **회원가입**(`POST /api/register`) → 계정 생성 (비밀번호는 bcrypt로 해시)
   - 사용자가 **로그인**(`POST /api/login`) → 세션에 `user_id` 저장
   - 로그인한 사용자는 **대시보드**(`/dashboard`)에서 주간 운동 통계 확인 가능
   - 사용자는 **오늘 러닝 완료** 버튼을 눌러 수동 기록 생성(`POST /api/workout-log`)
   - 사용자는 **채팅**(`/chat`)으로 AI에게 메시지 전송 → 서버는 `POST /api/chat`에서 프로필/최근 기록을 포함해 LLM에 요청
   - LLM 응답(추천 루틴)을 `WorkoutLog`로 저장(자동 기록), 응답은 프론트에 반환

   **라우트 및 API 요약**:
   - 페이지 라우트 (HTML 렌더링):
      - `GET /` : 루트(로그인 상태에 따라 리다이렉션)
      - `GET /login` : 로그인 페이지
      - `GET /register` : 회원가입 페이지
      - `GET /dashboard` : 대시보드(로그인 필요)
      - `GET /chat` : 채팅 UI(로그인 필요)
      - `GET /profile` : 프로필 상세(로그인 필요)
      - `GET /logout` : 로그아웃(페이지용)

   - API (JSON 응답):
      - `POST /api/register` : 회원가입(필수 필드 검증, 중복 검사, DB 저장)
      - `POST /api/login` : 로그인(비밀번호 검증, 세션 설정)
      - `POST /api/logout` : API용 로그아웃(세션 제거)
      - `GET /api/profile-details` : 프로필 조회(BMI 계산 포함)
      - `POST /api/profile-details` : 상세 프로필 업데이트(골격근량/체지방/지병)
      - `GET /api/dashboard` : 주간 운동 통계, 오늘 기록 유무 반환
      - `POST /api/workout-log` : 오늘 러닝 수동 기록 추가(중복 방지)
      - `POST /api/chat` : LLM 기반 채팅/추천 (프로필 + 최근 로그 포함)

   **데이터 모델 (요약)**:
   - `User`:
      - `id, username, email, password_hash`
      - `name, age, gender, height_cm, weight_kg`
      - `skeletal_muscle_mass, body_fat_mass, medical_conditions`
      - `is_detailed_profile_complete`(boolean)
   - `WorkoutLog`:
      - `id, user_id (FK), created_at`
      - `recommended_routine`(텍스트, LLM 응답)
      - `user_feedback`(텍스트)
      - `is_manual_log`(boolean)

   **주요 구현 포인트**:
   - 인증/세션:
      - Flask 세션 사용. 로그인 시 `session['user_id']`와 `session['username']`을 설정.
      - 페이지 렌더링용 `login_required_page`와 API용 `login_required`를 분리하여 동작 흐름 제어.

   - 비밀번호 및 보안:
      - `Flask-Bcrypt`로 비밀번호 해시 저장.
      - `app.config['SECRET_KEY']`는 환경변수(`FLASK_SECRET_KEY`)에서 읽음(개발 용 기본값 존재).

   - LLM 연동:
      - `call_llm()` 함수에서 OpenAI `chat/completions`(gpt-3.5-turbo) 호출.
      - 재시도(429/네트워크), 지수 백오프 로직 포함.
      - 프롬프트는 사용자 프로필, 최근 로그, 지병 정보를 포함하여 안전하고 보수적인 러닝 추천을 지시.

   - 프론트엔드 동작:
      - 각 템플릿에서 Fetch API를 사용 (`credentials: 'include'`)하여 세션 쿠키 전송.
      - `chat.html`: 사용자가 입력하면 `/api/chat` 호출, AI 응답을 채팅창에 표시.
      - `dashboard.html`: `/api/dashboard`로 주간 데이터 로드하고 캘린더/스탬프 형태로 렌더링. "오늘 러닝 완료" 버튼은 `/api/workout-log` 호출.
      - `profile_details.html`: `/api/profile-details`로 조회/업데이트, BMI 계산 결과 표시.

   **데이터베이스 & 마이그레이션**:
   - 애플리케이션 시작 시 `db.create_all()`을 호출해 테이블을 생성.
   - 기존 `workout_log` 스키마 변경(예: `recommended_routine` nullable 변경, `is_manual_log` 컬럼 추가)을 대비한 간단한 마이그레이션 코드가 `__main__` 블록에 포함되어 있음(SQLite 제약으로 인해 백업-재생성 방식 사용).

   **환경 변수 / 설정**:
   - `OPENAI_API_KEY`: LLM 호출용(환경변수 우선). 코드 내에 테스트용 키가 남아 있으므로 운영 전 제거 권장.
   - `FLASK_SECRET_KEY`: 세션 암호화용 비밀 키(환경변수 권장).
   - `SQLALCHEMY_DATABASE_URI`: 기본값은 `sqlite:///chatgympt.db`.

**로컬 실행 방법**:

1) **의존성 설치**:
```bash
pip install -r requirements.txt
```

2) **OpenAI API 키 준비**:
   - [OpenAI 공식 사이트](https://platform.openai.com/account/api-keys)에서 API 키 발급
   - 형식 예: `sk-proj-xxxxxxxxxxxxx`

3) **환경 변수 설정** (Windows PowerShell):
```powershell
# 현재 PowerShell 세션에 즉시 적용
$env:OPENAI_API_KEY = "sk-proj-your_actual_key_here"
$env:FLASK_SECRET_KEY = "your-secret-key-here"

# 또는 시스템 전역 환경변수 설정 (재부팅 필요)
setx OPENAI_API_KEY "sk-proj-your_actual_key_here"
setx FLASK_SECRET_KEY "your-secret-key-here"
```

4) **`.env` 파일 방식 (대체 방법, 권장)**:
프로젝트 루트(`app.py`가 있는 디렉터리)에 `.env` 파일 생성:
```
OPENAI_API_KEY=sk-proj-your_actual_key_here
FLASK_SECRET_KEY=your-secret-key-here
```
`.gitignore`에 `.env` 추가 (비밀 키 노출 방지):
```
.env
instance/
*.db
__pycache__/
```

5) **서버 실행**:
```bash
python app.py
```

6) **브라우저 접속**:
```
http://localhost:5000
```
초기 로그인은 회원가입 후 진행 가능합니다.   **보안·운영 주의사항**:
   - 코드에 하드코딩된 OpenAI 키가 있으므로 반드시 제거하고 환경변수로 관리하세요.
   - CORS 현재 설정은 전역 허용(`CORS(app, supports_credentials=True)`): 배포 시 도메인 제한 필요.
   - 세션 기반 인증을 사용하므로 HTTPS 환경에서 `SESSION_COOKIE_SECURE=True` 등 설정 권장.

   **권장 개선/다음 작업**:
   - OpenAI 키/민감 정보 `.env`로 관리 및 `.gitignore`에 포함 확인
   - 보다 견고한 마이그레이션(Flask-Migrate / Alembic) 도입
   - 테스트(단위/통합) 추가: 인증 흐름, API 응답, LLM 예외 처리
   - 프론트엔드 리팩터: 채팅 메시지 보관/로드, 페이징/무한 스크롤
   - 운영 시 로깅/모니터링(에러 수집, LLM 응답 지연/오류 모니터링)

   **참고: 코드 위치 안내**
   - LLM 호출 및 프롬프트: `app.py`의 `call_llm()` 및 `/api/chat` 핸들러
   - 인증/세션 관리: `app.py`의 `login_required` / `login_required_page`
   - DB 모델: `app.py` 상단의 `User`, `WorkoutLog` 클래스

   ---

   필요하시면 이 문서를 더 요약한 버전(예: README 한 페이지)이나, 운영 체크리스트(보안/배포 항목)로 정리해 드리겠습니다.
1. **패키지 설치**:

   ```bash

   pip install -r requirements.txt

   ```



2. **API 키 설정**:

   - `app.py` 파일 31번째 줄에 OpenAI API 키 입력



3. **서버 실행**:

   ```bash

   python app.py

