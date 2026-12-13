# 다음 세션 인수인계 및 프로젝트 메모

마지막 갱신: 2026-10-25

## 사용자 및 작업 방식

- 사용자는 Python 기초는 이해하지만 JavaScript, Vue.js, FastAPI는 초보자다.
- 설명은 한국어로, 쉬운 말과 작은 예제를 사용하고 생략된 배경 개념을 먼저
  풀어준다. `ref`, `watch`, `computed`, `RouterView`, `yield`, 데코레이터,
  트랜잭션처럼 낯선 용어는 해당 코드에서 어떤 역할을 하는지 연결해 설명한다.
- 구현할 때도 핵심 흐름을 이해하는 데 도움이 되는 짧은 한국어 주석을 선호한다.
  모든 줄을 주석으로 덮기보다 핵심 이유/데이터 흐름만 설명한다.
- 사용자가 코드에 대한 질문을 하면, 별도 구현 요청이 없는 한 설명 위주로 답하고
  불필요한 코드를 변경하지 않는다.

## 제품 방향

- 한국어 단일 숙소 사이트. 푸른고래카라반 사이트의 정보 구조를 참고하되
  제3자의 글, 이미지, 브랜드, 소스 코드를 복사하지 않는다.
- Vue.js 프론트엔드 + FastAPI 백엔드.
- GitHub는 코드/이슈 및 `~.github.io` 프론트엔드 주소에 사용한다.
- Oracle Cloud는 API와 예약 데이터 서버로 계획한다.
- 숙소/객실/가격/정책/주소/연락처/이미지는 현재 전부 수정 가능한 임시 콘텐츠.
- 예약 가능한 날짜 조회, 방문객 온라인 예약 신청, 운영자 예약 관리가 목표.
- 결제는 아직 범위 밖.

## 프로젝트 현재 상태

### 구현됨

- 프론트엔드: Vue 3, Vite, Vue Router.
- 페이지: 홈, 객실 목록, 객실 상세, 숙소 소개, 이용 안내, 예약 안내.
- Vue Router는 `createWebHashHistory()`를 사용하여 GitHub Pages에서 서버
  재작성 설정 없이 페이지 경로를 처리한다.
- 객실 목록은 FastAPI API로 받아오며 이미지 파일은 `frontend/src/data/rooms.js`
  에서 ID별 임시 SVG에 연결한다.
- 예약 UI는 지난 체크인 날짜를 막고, 체크아웃의 최소 날짜를 체크인 다음 날로
  갱신한다. UI 체크 외에도 백엔드에서 날짜와 인원, 중복을 다시 검증한다.
- 백엔드: FastAPI, SQLite. API: `GET /api/health`, `GET /api/rooms`,
  `GET /api/availability`, `POST /api/reservations`.
- 예약은 `pending`으로 저장한다. `pending`/`confirmed`가 객실 날짜를 점유하고,
  `rejected`/`cancelled`는 점유하지 않는다.
- `DATABASE_PATH` 환경 변수로 SQLite 위치를 설정할 수 있다. 기본 위치는
  `backend/data/bookings.sqlite3`. 서버를 끄더라도 파일을 지우지 않는 한 데이터는
  유지된다. 클라우드 배포 시 영구 디스크/백업이 필요하다.
- 이해용 문서 `CODE-ROADMAP.md` 및 실행 문서 `README.md`가 존재한다.
- 현재 관리자 관리 UI/API는 없음. 프로젝트는 실제 고객 예약 운영에 아직 적합하지 않음.

### 주요 파일

- `PLAN.md`: 전체 방향, 구현 상태, 다음 단계와 출시 완료 기준.
- `CODE-ROADMAP.md`: 초보자용 파일 읽기 지도와 코드 데이터 흐름 설명.
- `README.md`: 로컬 실행 방법.
- `frontend/src/main.js`: Vue 앱 시작 및 라우터 연결.
- `frontend/src/router.js`: URL 경로와 페이지 매핑, 해시 히스토리.
- `frontend/src/App.vue`: 공통 헤더/모바일 메뉴/푸터/RouterView.
- `frontend/src/views/`: 각 페이지. 특히 `BookingView.vue`가 예약 검색과 신청 담당.
- `frontend/src/composables/useRooms.js`: 여러 페이지에서 공유하는 객실 API 로딩.
- `frontend/src/data/rooms.js`: 객실 ID↔임시 SVG 이미지 및 상세 템플릿 데이터.
- `backend/app/main.py`: DB 초기화, Pydantic 입력 검증, API, 트랜잭션과 중복 확인.
- `backend/data/bookings.sqlite3`: 로컬 예약 파일. 실제 데이터가 있을 수 있으므로
  확인 없이 삭제/초기화하지 않는다.

## 로컬 실행

PowerShell 창 하나에서 백엔드:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload
```

백엔드 가상 환경이 없다면 `README.md`의 venv 생성 및 requirements 설치 단계를
먼저 따른다. API 문서는 http://localhost:8000/docs.

다른 PowerShell 창에서 프론트엔드:

```powershell
cd frontend
npm run dev
```

사이트는 http://localhost:5173.

## 최근 검증

- `frontend`에서 `npm run build` 성공.
- `backend/app/main.py` Python 컴파일 성공.
- API의 지난 날짜 거부, 예약 신청, 날짜 겹침 거부를 확인.
- 브라우저에서 여섯 페이지 라우팅과 모바일 화면의 가로 넘침 없음 확인.
- 브라우저 예약 신청 성공 확인.
- 이전 검증에서 8000 포트가 이미 다른 API 프로세스에 점유된 적이 있다. 포트
  충돌 시 이미 실행 중인 프로세스를 임의 종료하지 말고, 어떤 API/DB를 쓰는지
  확인한 뒤 진행한다.
- 테스트 예약 정리 시 기록이 어느 DB에 저장되었는지 확인하지 못했던 이력이 있다.
  기존 SQLite 파일을 삭제하거나 초기화하지 말 것.

## 다음 권장 구현

예약 관리 화면을 만들기 전에 사용자가 이해할 수 있도록 단계적으로 진행한다.

1. 백엔드 예약 조회와 상태 변경 API 설계/구현.
2. 실제 운영에 쓰기 전에 안전한 관리자 인증/권한 검사를 추가한다. 비밀번호나
   인증 토큰을 프론트엔드 번들에 하드코딩하지 않는다.
3. 운영자 로그인/예약 목록 UI에서 API를 연결하고 상태를 확인/갱신한다.
4. 차단 날짜 기능 추가.
5. API 및 UI 동작 테스트.
6. 이후 GitHub Pages와 Oracle Cloud 배포를 설정한다.

각 단계의 코드 개념을 먼저 짧게 설명하고, 핵심 흐름에 초보자용 한국어 주석을
남긴다. 보안은 단순 데모 로그인으로 대체하지 않고, 공개 배포 전 서버에서
실제 인증·권한 검사를 강제해야 한다.
