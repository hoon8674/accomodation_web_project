# 코드 이해 로드맵

이 문서는 현재 프로젝트가 어떻게 움직이는지 따라가며 읽도록 만든 안내서입니다.
Python 기초 지식이 있다면 FastAPI 쪽을 먼저 보고, 그 다음 Vue에서 화면과 API가
어떻게 연결되는지 살펴보면 이해하기 쉽습니다.

## 먼저 전체 그림 보기

```text
브라우저
  └─ Vue 화면: frontend/
       ├─ 경로에 맞는 페이지 선택: src/router.js
       ├─ 화면과 사용자 입력: src/views/
       └─ fetch()로 요청 ──────────────────┐
                                           ↓
                                  FastAPI: backend/app/main.py
                                           ↓
                                     SQLite 파일
```

- **Vue 프론트엔드**는 방문객이 보고 클릭하는 화면을 만듭니다.
- **FastAPI 백엔드**는 객실 정보와 예약 데이터를 읽고, 예약 규칙을 서버에서
  검사합니다.
- **SQLite**는 현재 로컬 개발용 데이터베이스입니다. 서버를 처음 실행하면
  `backend/data/bookings.sqlite3` 파일이 만들어집니다.
- 프론트엔드는 API 응답을 화면에 표시합니다. 브라우저의 화면만으로 예약을
  확정하지 않습니다.

## 파일을 읽는 추천 순서

### 1. 앱 시작: `frontend/src/main.js`

Vue 앱을 만들고 공통 `App.vue`와 페이지 이동 규칙인 `router.js`를 연결합니다.
마지막의 `mount('#app')`이 `frontend/index.html` 안의 `<div id="app">`에 앱을
표시합니다.

### 2. 페이지 이동: `frontend/src/router.js`

URL과 Vue 페이지 파일의 연결표입니다.

| URL 경로 | 보여주는 파일 |
|---|---|
| `/` | `frontend/src/views/HomeView.vue` |
| `/rooms` | `frontend/src/views/RoomsView.vue` |
| `/rooms/:id` | `frontend/src/views/RoomDetailView.vue` |
| `/about` | `frontend/src/views/AboutView.vue` |
| `/guide` | `frontend/src/views/GuideView.vue` |
| `/booking` | `frontend/src/views/BookingView.vue` |

`/:id`는 실제 객실 ID가 들어가는 자리입니다. 예를 들어
`/#/rooms/ocean-room-01`은 `id` 값이 `ocean-room-01`인 객실 상세 페이지입니다.
`createWebHashHistory()` 때문에 `#` 뒤에서 페이지를 바꿉니다. 이 방식은 별도
서버 설정 없이 GitHub Pages에서 각 페이지를 열고 새로고침할 수 있게 합니다.

### 3. 공통 틀: `frontend/src/App.vue`

모든 페이지에 공통으로 보이는 상단 메뉴, 모바일 메뉴, 하단 정보를 담습니다.
`<RouterView />`가 현재 경로의 페이지를 표시합니다. 메뉴를 누르면 브라우저 전체를
다시 불러오지 않고 내용만 해당 페이지로 바뀝니다.

### 4. 객실 정보: `frontend/src/composables/useRooms.js`

여러 페이지에서 같이 쓰는 객실 불러오기 로직입니다.

1. `fetch()`로 `GET /api/rooms`를 호출합니다.
2. 응답을 JSON으로 읽습니다.
3. `src/data/rooms.js`에 있는 이미지 연결표를 각 객실에 붙입니다.
4. 로딩이 끝나면 `loading`을 끄고, 실패하면 `error`에 안내 문구를 저장합니다.

`ref(...)`는 값이 바뀔 때 Vue가 그 값을 사용하는 화면을 자동으로 다시 그리도록
만드는 상자라고 생각하면 됩니다. 따라서 `rooms.value`가 채워지면 객실 목록이
화면에 나타납니다. 화면 템플릿에서는 보통 `.value`를 쓰지 않습니다.

### 5. 예약 흐름: `frontend/src/views/BookingView.vue`

예약은 두 번의 API 요청으로 나뉩니다.

1. 방문객이 체크인/체크아웃/인원을 입력합니다.
2. `min` 속성이 지난 체크인 날짜와 체크아웃 최소 날짜를 날짜 선택기에서 막습니다.
   체크인 날짜를 바꾸면 `watch()`가 체크아웃 날짜와 기존 검색 결과를 정리합니다.
3. “예약 가능 객실 찾기”를 누르면 `searchAvailability()`가
   `GET /api/availability`를 호출합니다.
4. API가 돌려준 객실 목록에서 예약할 객실을 선택합니다.
5. 이름/연락처를 입력하고 신청하면 `submitBooking()`이
   `POST /api/reservations`를 호출합니다.
6. 성공이나 오류 메시지를 화면에 표시합니다.

날짜 선택기의 `min`은 편리한 브라우저 안내입니다. 실제 규칙은 브라우저 요청을
직접 만들 수도 있으므로 백엔드에서도 다시 검증합니다.

### 6. 객실 페이지: `frontend/src/views/RoomsView.vue`,
`frontend/src/views/RoomDetailView.vue`

두 페이지 모두 `useRooms()`를 이용해 객실 데이터를 가져옵니다. 객실 상세 페이지는
URL의 `:id`와 API 응답의 객실 ID를 비교해 표시할 객실을 찾습니다.
객실별 이미지와 추가 소개/편의시설 템플릿은 `frontend/src/data/rooms.js`에 있습니다.

### 7. API와 DB: `backend/app/main.py`

FastAPI에서 `@app.get(...)` 또는 `@app.post(...)`가 붙은 함수가 API 주소입니다.
Python 데코레이터를 이미 보셨다면 “이 함수에 웹 주소를 연결하는 표시”로 보면 됩니다.

| API | 역할 |
|---|---|
| `GET /api/health` | 서버가 실행 중인지 확인 |
| `GET /api/rooms` | 객실 목록 읽기 |
| `GET /api/availability` | 날짜와 인원에 맞는 예약 가능 객실 읽기 |
| `POST /api/reservations` | 예약 신청을 검사하고 저장 |

주요 코드 흐름:

1. 서버가 시작될 때 `lifespan()`이 `initialize_database()`를 호출합니다.
2. DB가 준비되면 API 함수들이 `connect_database()`를 통해 연결합니다.
3. `ReservationRequest`는 Pydantic 모델입니다. 요청 JSON을 Python 값으로 바꾸고,
   필수 입력/길이/날짜/인원 제한을 검사합니다. Python의 입력 데이터 클래스와
   검증기를 함께 둔 것처럼 생각할 수 있습니다.
4. `create_reservation()`은 객실이 있는지, 인원 제한을 넘지 않는지, 기존 신청과
   날짜가 겹치지 않는지 확인한 뒤 SQLite에 저장합니다.
5. 날짜가 겹치는 기준은 `기존 체크인 < 새 체크아웃` 그리고
   `기존 체크아웃 > 새 체크인`입니다. 따라서 한 예약이 체크아웃하는 날 다른
   예약이 체크인하는 것은 허용합니다.
6. 신청과 확정 상태(`pending`, `confirmed`)는 해당 날짜를 차지합니다. 취소/거절
   상태는 예약 가능 객실 계산에서 제외합니다.

### 8. 화면 스타일과 이미지

- `frontend/src/style.css`: 색상, 간격, 페이지 배치, 모바일 화면 크기별 스타일.
- `frontend/src/assets/`: 임시 SVG 그림. 실제 사진을 준비하면 이 파일을 교체하거나
  `src/data/rooms.js`의 연결을 수정합니다.
- `frontend/index.html`: 한국어 문서 설정과 기본 페이지 제목/검색 설명.

## 작은 변경을 따라 해보기

1. **문구 변경**: 각 `src/views/`의 `<template>` 안에 표시되는 한국어 문장을
   찾아 수정해 봅니다.
2. **객실 이미지 연결 변경**: `src/data/rooms.js`에서 객실 ID와 이미지 경로를
   연결한 `roomImages`를 살펴봅니다.
3. **객실 이름/가격 변경**: 현재는 `backend/app/main.py`의 `ROOMS`가 임시 객실
   원본입니다. 백엔드를 재시작하면 이 값이 DB에 반영됩니다.
4. **예약 화면 변경**: `BookingView.vue`에서 입력 화면(template)과 요청 함수
   (`searchAvailability`, `submitBooking`)를 각각 살펴봅니다.
5. 한 번에 한 가지를 바꾸고 프론트엔드 `npm run build` 또는 해당 API를 확인합니다.

## 로컬 실행

실행 명령과 설치 방법은 [README.md](./README.md)를 참고하세요. 프론트엔드와
백엔드는 각각 별도의 터미널에서 실행합니다. API 문서는 백엔드를 실행한 뒤
http://localhost:8000/docs 에서 볼 수 있습니다.

## 아직 구현되지 않은 것

- 운영자 로그인과 예약 관리 화면/API
- 날짜 차단 관리
- 결제
- 실제 숙소 콘텐츠와 운영 정책
- 운영 배포용 인증, 보안 설정, DB 백업과 배포 자동화

현재 예약 신청은 저장되지만 방문객이 직접 운영자 화면에서 관리할 수는 없습니다.
