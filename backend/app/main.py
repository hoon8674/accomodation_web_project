import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager, contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated, Iterator, Literal

from fastapi import Cookie, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from starlette.responses import RedirectResponse

from app.config import BASE_DIR
from app.oauth import (
    PROVIDERS,
    OAuthProviderError,
    authorization_url,
    exchange_code,
    provider_settings,
)


DATABASE_PATH = Path(os.environ.get("DATABASE_PATH", BASE_DIR / "data" / "bookings.sqlite3"))
ADMIN_SESSION_COOKIE = "admin_session"
ADMIN_SESSION_TTL = 8 * 60 * 60
CUSTOMER_SESSION_COOKIE = "customer_session"
CUSTOMER_SESSION_TTL = 30 * 24 * 60 * 60
OAUTH_STATE_TTL = 10 * 60
logger = logging.getLogger(__name__)

# 처음 시작할 때 넣는 편집용 객실 데이터입니다. 실제 운영 정보로 교체할 수 있습니다.
ROOMS = (
    {
        "id": "ocean-room-01",
        "name": "오션 테라스",
        "type": "바다 전망 · 2인",
        "description": "바다를 바라보며 둘만의 시간을 보내는 객실",
        "capacity": 2,
        "nightly_rate": 180000,
    },
    {
        "id": "garden-room-02",
        "name": "가든 스테이",
        "type": "정원 · 2인",
        "description": "초록 정원과 작은 테라스가 있는 아늑한 공간",
        "capacity": 2,
        "nightly_rate": 150000,
    },
    {
        "id": "family-room-03",
        "name": "패밀리 하우스",
        "type": "독채 · 4인",
        "description": "가족과 친구가 함께 머물기 좋은 독채형 객실",
        "capacity": 4,
        "nightly_rate": 230000,
    },
)


@contextmanager
def connect_database() -> Iterator[sqlite3.Connection]:
    # 각 API 요청에서 연결을 열고, 요청 처리가 끝나면 항상 닫습니다.
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH, timeout=10, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
    finally:
        connection.close()


def initialize_database() -> None:
    # 테이블이 없을 때 만들고, 임시 객실을 rooms 테이블에 넣거나 최신 값으로 갱신합니다.
    with connect_database() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS rooms (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                room_type TEXT NOT NULL,
                description TEXT NOT NULL,
                capacity INTEGER NOT NULL CHECK (capacity > 0),
                nightly_rate INTEGER NOT NULL CHECK (nightly_rate >= 0),
                weekday_rate INTEGER CHECK (weekday_rate >= 0),
                weekend_rate INTEGER CHECK (weekend_rate >= 0)
            );
            CREATE TABLE IF NOT EXISTS customers (
                id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS oauth_identities (
                provider TEXT NOT NULL,
                subject TEXT NOT NULL,
                customer_id TEXT NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (provider, subject)
            );
            CREATE TABLE IF NOT EXISTS customer_sessions (
                token_hash TEXT PRIMARY KEY,
                customer_id TEXT NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
                expires_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS oauth_states (
                state_hash TEXT PRIMARY KEY,
                provider TEXT NOT NULL,
                return_to TEXT NOT NULL,
                intent TEXT NOT NULL DEFAULT 'login',
                customer_id TEXT REFERENCES customers(id) ON DELETE CASCADE,
                expires_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reservations (
                id TEXT PRIMARY KEY,
                room_id TEXT NOT NULL REFERENCES rooms(id),
                customer_id TEXT REFERENCES customers(id),
                guest_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                check_in TEXT NOT NULL,
                check_out TEXT NOT NULL,
                guests INTEGER NOT NULL CHECK (guests > 0),
                request TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'confirmed', 'rejected', 'cancelled')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                total_price INTEGER NOT NULL DEFAULT 0,
                price_breakdown TEXT NOT NULL DEFAULT '[]'
            );
            CREATE TABLE IF NOT EXISTS seasonal_rates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id TEXT NOT NULL REFERENCES rooms(id),
                season TEXT NOT NULL CHECK (season IN ('peak', 'shoulder', 'off', 'custom')),
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                nightly_rate INTEGER NOT NULL CHECK (nightly_rate >= 0),
                weekday_rate INTEGER CHECK (weekday_rate >= 0),
                weekend_rate INTEGER CHECK (weekend_rate >= 0),
                CHECK (start_date <= end_date)
            );
            CREATE TABLE IF NOT EXISTS room_season_rates (
                room_id TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
                season TEXT NOT NULL CHECK (season IN ('peak', 'shoulder', 'off')),
                weekday_rate INTEGER NOT NULL CHECK (weekday_rate >= 0),
                weekend_rate INTEGER NOT NULL CHECK (weekend_rate >= 0),
                PRIMARY KEY (room_id, season)
            );
            CREATE TABLE IF NOT EXISTS room_blocks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id TEXT NOT NULL REFERENCES rooms(id),
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                reason TEXT NOT NULL DEFAULT '',
                CHECK (start_date <= end_date)
            );
            CREATE TABLE IF NOT EXISTS room_groups (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS room_group_members (
                group_id TEXT NOT NULL REFERENCES room_groups(id) ON DELETE CASCADE,
                room_id TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
                PRIMARY KEY (group_id, room_id)
            );
            CREATE INDEX IF NOT EXISTS idx_reservations_room_dates
                ON reservations(room_id, check_in, check_out, status);
            CREATE INDEX IF NOT EXISTS idx_seasonal_rates_room_dates
                ON seasonal_rates(room_id, start_date, end_date);
            CREATE INDEX IF NOT EXISTS idx_room_blocks_room_dates
                ON room_blocks(room_id, start_date, end_date);
            """
        )
        reservation_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(reservations)").fetchall()
        }
        if "total_price" not in reservation_columns:
            connection.execute(
                "ALTER TABLE reservations ADD COLUMN total_price INTEGER NOT NULL DEFAULT 0"
            )
        if "price_breakdown" not in reservation_columns:
            connection.execute(
                "ALTER TABLE reservations ADD COLUMN price_breakdown TEXT NOT NULL DEFAULT '[]'"
            )
        if "customer_id" not in reservation_columns:
            connection.execute(
                "ALTER TABLE reservations ADD COLUMN customer_id TEXT REFERENCES customers(id)"
            )
        oauth_state_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(oauth_states)").fetchall()
        }
        if "intent" not in oauth_state_columns:
            connection.execute(
                "ALTER TABLE oauth_states ADD COLUMN intent TEXT NOT NULL DEFAULT 'login'"
            )
        if "customer_id" not in oauth_state_columns:
            connection.execute(
                "ALTER TABLE oauth_states ADD COLUMN customer_id TEXT REFERENCES customers(id)"
            )
        room_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(rooms)").fetchall()
        }
        for column in ("weekday_rate", "weekend_rate"):
            if column not in room_columns:
                connection.execute(f"ALTER TABLE rooms ADD COLUMN {column} INTEGER")
        seasonal_rate_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(seasonal_rates)").fetchall()
        }
        for column in ("weekday_rate", "weekend_rate"):
            if column not in seasonal_rate_columns:
                connection.execute(f"ALTER TABLE seasonal_rates ADD COLUMN {column} INTEGER")
        seasonal_rates_schema = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'seasonal_rates'"
        ).fetchone()["sql"]
        if "'custom'" not in seasonal_rates_schema:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("ALTER TABLE seasonal_rates RENAME TO seasonal_rates_legacy")
            connection.execute(
                """
                CREATE TABLE seasonal_rates (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    room_id TEXT NOT NULL REFERENCES rooms(id),
                    season TEXT NOT NULL CHECK (
                        season IN ('peak', 'shoulder', 'off', 'custom')
                    ),
                    start_date TEXT NOT NULL,
                    end_date TEXT NOT NULL,
                    nightly_rate INTEGER NOT NULL CHECK (nightly_rate >= 0),
                    weekday_rate INTEGER CHECK (weekday_rate >= 0),
                    weekend_rate INTEGER CHECK (weekend_rate >= 0),
                    CHECK (start_date <= end_date)
                )
                """
            )
            connection.execute(
                """
                INSERT INTO seasonal_rates (
                    id, room_id, season, start_date, end_date, nightly_rate,
                    weekday_rate, weekend_rate
                )
                SELECT id, room_id, season, start_date, end_date, nightly_rate,
                       weekday_rate, weekend_rate
                FROM seasonal_rates_legacy
                """
            )
            connection.execute("DROP TABLE seasonal_rates_legacy")
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_seasonal_rates_room_dates
                ON seasonal_rates(room_id, start_date, end_date)
                """
            )
            connection.execute("COMMIT")
        for room in ROOMS:
            connection.execute(
                """
                INSERT INTO rooms (id, name, room_type, description, capacity, nightly_rate)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    room_type = excluded.room_type,
                    description = excluded.description,
                    capacity = excluded.capacity
                """,
                (
                    room["id"],
                    room["name"],
                    room["type"],
                    room["description"],
                    room["capacity"],
                    room["nightly_rate"],
                ),
            )
        connection.execute(
            """
            UPDATE rooms
            SET weekday_rate = COALESCE(weekday_rate, nightly_rate),
                weekend_rate = COALESCE(weekend_rate, nightly_rate)
            """
        )


@asynccontextmanager
async def lifespan(_: FastAPI):
    # FastAPI 서버 시작 시 DB를 준비합니다. yield 뒤는 서버 종료 시 실행됩니다.
    initialize_database()
    yield


app = FastAPI(
    title="파도담 스테이 예약 API",
    description="임시 숙소 콘텐츠와 예약 가능 여부 및 예약 신청 API",
    version="0.1.0",
    lifespan=lifespan,
)

allowed_origins = [
    origin.strip()
    for origin in os.environ.get(
        "FRONTEND_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)


class AdminLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class ReservationStatusUpdate(BaseModel):
    status: Literal["confirmed", "rejected", "cancelled"]


class SeasonalRateRequest(BaseModel):
    room_id: str = Field(min_length=1, max_length=80)
    season: Literal["peak", "shoulder", "off", "custom"]
    start_date: date
    end_date: date
    nightly_rate: int | None = Field(default=None, ge=0)
    weekday_rate: int | None = Field(default=None, ge=0)
    weekend_rate: int | None = Field(default=None, ge=0)

    @field_validator("weekend_rate")
    @classmethod
    def rates_must_be_provided_together(cls, value: int | None, info) -> int | None:
        weekday_rate = info.data.get("weekday_rate")
        nightly_rate = info.data.get("nightly_rate")
        if (weekday_rate is None) != (value is None):
            raise ValueError("주중 요금과 주말 요금을 함께 입력해 주세요.")
        if weekday_rate is None and value is None:
            raise ValueError("1박 요금을 입력해 주세요.")
        return value

    @field_validator("end_date")
    @classmethod
    def end_date_not_before_start(cls, value: date, info) -> date:
        start_date = info.data.get("start_date")
        if start_date and value < start_date:
            raise ValueError("종료일은 시작일보다 빠를 수 없습니다.")
        return value


class RoomBlockRequest(BaseModel):
    room_id: str = Field(min_length=1, max_length=80)
    start_date: date
    end_date: date
    reason: str = Field(default="", max_length=200)

    @field_validator("end_date")
    @classmethod
    def end_date_not_before_start(cls, value: date, info) -> date:
        start_date = info.data.get("start_date")
        if start_date and value < start_date:
            raise ValueError("종료일은 시작일보다 빠를 수 없습니다.")
        return value


class BaseRateRequest(BaseModel):
    nightly_rate: int | None = Field(default=None, ge=0)
    weekday_rate: int | None = Field(default=None, ge=0)
    weekend_rate: int | None = Field(default=None, ge=0)

    @field_validator("weekend_rate")
    @classmethod
    def rates_must_be_provided_together(cls, value: int | None, info) -> int | None:
        weekday_rate = info.data.get("weekday_rate")
        nightly_rate = info.data.get("nightly_rate")
        if (weekday_rate is None) != (value is None):
            raise ValueError("주중 요금과 주말 요금을 함께 입력해 주세요.")
        if weekday_rate is None and value is None:
            raise ValueError("기본 요금을 입력해 주세요.")
        return value


class RoomSeasonRateRequest(BaseModel):
    weekday_rate: int = Field(ge=0)
    weekend_rate: int = Field(ge=0)


class RoomGroupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    room_ids: list[str] = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def group_name_cannot_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("그룹 이름을 입력해 주세요.")
        return value

    @field_validator("room_ids")
    @classmethod
    def room_ids_must_be_unique(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("같은 객실을 중복으로 선택할 수 없습니다.")
        return value


class BulkSeasonalRateRequest(BaseModel):
    room_ids: list[str] = Field(min_length=1, max_length=100)
    season: Literal["peak", "shoulder", "off", "custom"]
    start_date: date
    end_date: date
    pricing_mode: Literal["custom", "registered"] = "custom"
    nightly_rate: int | None = Field(default=None, ge=0)
    weekday_rate: int | None = Field(default=None, ge=0)
    weekend_rate: int | None = Field(default=None, ge=0)

    @field_validator("room_ids")
    @classmethod
    def room_ids_must_be_unique(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("같은 객실을 중복으로 선택할 수 없습니다.")
        return value

    @field_validator("end_date")
    @classmethod
    def end_date_not_before_start(cls, value: date, info) -> date:
        start_date = info.data.get("start_date")
        if start_date and value < start_date:
            raise ValueError("종료일은 시작일보다 빠를 수 없습니다.")
        return value

    @field_validator("weekend_rate")
    @classmethod
    def rates_must_be_provided_together(cls, value: int | None, info) -> int | None:
        if info.data.get("pricing_mode") == "registered":
            return value
        weekday_rate = info.data.get("weekday_rate")
        nightly_rate = info.data.get("nightly_rate")
        if (weekday_rate is None) != (value is None):
            raise ValueError("주중 요금과 주말 요금을 함께 입력해 주세요.")
        if weekday_rate is None and value is None:
            raise ValueError("1박 요금을 입력해 주세요.")
        return value


class BulkRoomBlockRequest(BaseModel):
    room_ids: list[str] = Field(min_length=1, max_length=100)
    start_date: date
    end_date: date
    reason: str = Field(default="", max_length=200)

    @field_validator("room_ids")
    @classmethod
    def room_ids_must_be_unique(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("같은 객실을 중복으로 선택할 수 없습니다.")
        return value

    @field_validator("end_date")
    @classmethod
    def end_date_not_before_start(cls, value: date, info) -> date:
        start_date = info.data.get("start_date")
        if start_date and value < start_date:
            raise ValueError("종료일은 시작일보다 빠를 수 없습니다.")
        return value


class ReservationRequest(BaseModel):
    # 이 모델은 예약 요청의 필수 항목, 글자 수, 날짜를 서버에서 검증합니다.
    room_id: str = Field(min_length=1, max_length=80)
    guest_name: str = Field(min_length=1, max_length=60)
    phone: str = Field(min_length=7, max_length=30)
    check_in: date
    check_out: date
    guests: int = Field(ge=1, le=20)
    request: str = Field(default="", max_length=500)

    @field_validator("guest_name", "phone")
    @classmethod
    def required_values_cannot_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("빈 값은 입력할 수 없습니다.")
        return value

    @field_validator("check_out")
    @classmethod
    def checkout_after_checkin(cls, value: date, info) -> date:
        check_in = info.data.get("check_in")
        if check_in and value <= check_in:
            raise ValueError("체크아웃 날짜는 체크인 날짜보다 뒤여야 합니다.")
        if value <= date.today():
            raise ValueError("체크아웃 날짜를 오늘 이후로 선택해 주세요.")
        return value

    @field_validator("check_in")
    @classmethod
    def checkin_not_in_the_past(cls, value: date) -> date:
        if value < date.today():
            raise ValueError("지난 날짜는 예약할 수 없습니다.")
        return value


def create_admin_session(username: str, secret: str) -> str:
    expires_at = int(time.time()) + ADMIN_SESSION_TTL
    payload = base64.urlsafe_b64encode(
        json.dumps({"sub": username, "exp": expires_at}, separators=(",", ":")).encode()
    ).rstrip(b"=")
    signature = hmac.new(secret.encode(), payload, hashlib.sha256).digest()
    return f"{payload.decode()}.{base64.urlsafe_b64encode(signature).rstrip(b'=').decode()}"


def opaque_token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def oauth_state_cookie_name(state: str) -> str:
    return f"oauth_state_{opaque_token_hash(state)[:20]}"


def create_customer_session(
    connection: sqlite3.Connection, customer_id: str
) -> str:
    token = secrets.token_urlsafe(32)
    connection.execute(
        """
        INSERT INTO customer_sessions (token_hash, customer_id, expires_at)
        VALUES (?, ?, ?)
        """,
        (opaque_token_hash(token), customer_id, int(time.time()) + CUSTOMER_SESSION_TTL),
    )
    return token


def find_customer_session(token: str | None) -> dict | None:
    if not token:
        return None
    with connect_database() as connection:
        row = connection.execute(
            """
            SELECT customers.id, customers.display_name
            FROM customer_sessions
            JOIN customers ON customers.id = customer_sessions.customer_id
            WHERE customer_sessions.token_hash = ?
              AND customer_sessions.expires_at > ?
            """,
            (opaque_token_hash(token), int(time.time())),
        ).fetchone()
    return dict(row) if row else None


def require_customer(
    customer_session: Annotated[str | None, Cookie()] = None,
) -> dict:
    customer = find_customer_session(customer_session)
    if customer is None:
        raise HTTPException(status_code=401, detail="예약 전 소셜 로그인이 필요합니다.")
    return customer


def consume_oauth_state(state: str, provider: str) -> dict:
    state_hash = opaque_token_hash(state)
    with connect_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            """
            SELECT provider, return_to, intent, customer_id, expires_at
            FROM oauth_states
            WHERE state_hash = ?
            """,
            (state_hash,),
        ).fetchone()
        connection.execute("DELETE FROM oauth_states WHERE state_hash = ?", (state_hash,))
        connection.execute("COMMIT")
    if (
        row is None
        or row["provider"] != provider
        or row["expires_at"] <= int(time.time())
    ):
        raise HTTPException(status_code=400, detail="로그인 요청이 만료되었거나 유효하지 않습니다.")
    return dict(row)


class OAuthAccountAlreadyLinked(Exception):
    pass


def link_customer_identity(
    provider: str, profile: dict[str, str], customer_id: str
) -> None:
    with connect_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        identity = connection.execute(
            """
            SELECT customer_id FROM oauth_identities
            WHERE provider = ? AND subject = ?
            """,
            (provider, profile["subject"]),
        ).fetchone()
        if identity and identity["customer_id"] != customer_id:
            connection.execute("ROLLBACK")
            raise OAuthAccountAlreadyLinked
        if identity is None:
            connection.execute(
                """
                INSERT INTO oauth_identities (provider, subject, customer_id)
                VALUES (?, ?, ?)
                """,
                (provider, profile["subject"], customer_id),
            )
        connection.execute("COMMIT")


def save_customer_identity(provider: str, profile: dict[str, str]) -> tuple[str, str]:
    with connect_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        identity = connection.execute(
            """
            SELECT customer_id FROM oauth_identities
            WHERE provider = ? AND subject = ?
            """,
            (provider, profile["subject"]),
        ).fetchone()
        if identity:
            customer_id = identity["customer_id"]
            connection.execute(
                "UPDATE customers SET display_name = ? WHERE id = ?",
                (profile["name"], customer_id),
            )
        else:
            customer_id = uuid.uuid4().hex
            connection.execute(
                "INSERT INTO customers (id, display_name) VALUES (?, ?)",
                (customer_id, profile["name"]),
            )
            connection.execute(
                """
                INSERT INTO oauth_identities (provider, subject, customer_id)
                VALUES (?, ?, ?)
                """,
                (provider, profile["subject"], customer_id),
            )
        token = create_customer_session(connection, customer_id)
        connection.execute("DELETE FROM customer_sessions WHERE expires_at <= ?", (int(time.time()),))
        connection.execute("COMMIT")
    return token, customer_id


def frontend_auth_redirect(return_to: str, result: str) -> RedirectResponse:
    frontend_url = os.environ.get("FRONTEND_PUBLIC_URL", "http://localhost:5173").rstrip("/")
    routes = {"booking": "booking"}
    route = routes.get(return_to)
    if route is None:
        raise HTTPException(status_code=400, detail="로그인 후 이동할 페이지가 유효하지 않습니다.")
    return RedirectResponse(
        f"{frontend_url}/#/{route}?{result}",
        status_code=303,
    )


def require_admin(admin_session: Annotated[str | None, Cookie()] = None) -> str:
    secret = os.environ.get("ADMIN_SESSION_SECRET")
    if not secret or not admin_session:
        raise HTTPException(status_code=401, detail="관리자 인증이 필요합니다.")
    try:
        encoded_payload, encoded_signature = admin_session.split(".", 1)
        payload = encoded_payload.encode()
        supplied_signature = base64.urlsafe_b64decode(
            encoded_signature + "=" * (-len(encoded_signature) % 4)
        )
        expected_signature = hmac.new(secret.encode(), payload, hashlib.sha256).digest()
        if not hmac.compare_digest(supplied_signature, expected_signature):
            raise ValueError("Invalid signature")
        claims = json.loads(
            base64.urlsafe_b64decode(payload + b"=" * (-len(payload) % 4))
        )
        username = claims["sub"]
        if (
            not isinstance(username, str)
            or username != os.environ.get("ADMIN_USERNAME")
            or not isinstance(claims["exp"], int)
            or claims["exp"] <= int(time.time())
        ):
            raise ValueError("Invalid session")
        return username
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=401, detail="관리자 인증이 만료되었거나 유효하지 않습니다.") from error


def nightly_price(
    connection: sqlite3.Connection,
    room_id: str,
    stay_date: date,
    base_weekday_rate: int,
    base_weekend_rate: int,
) -> tuple[int, str | None]:
    seasonal_rate = connection.execute(
        """
        SELECT nightly_rate, weekday_rate, weekend_rate, season
        FROM seasonal_rates
        WHERE room_id = ? AND start_date <= ? AND end_date >= ?
        """,
        (room_id, stay_date.isoformat(), stay_date.isoformat()),
    ).fetchone()
    if seasonal_rate:
        is_weekend = stay_date.weekday() in (4, 5)
        rate = seasonal_rate["weekend_rate" if is_weekend else "weekday_rate"]
        return rate if rate is not None else seasonal_rate["nightly_rate"], seasonal_rate["season"]
    return (
        base_weekend_rate if stay_date.weekday() in (4, 5) else base_weekday_rate,
        None,
    )


def price_stay(
    connection: sqlite3.Connection,
    room_id: str,
    check_in: date,
    check_out: date,
    base_weekday_rate: int,
    base_weekend_rate: int,
) -> tuple[list[dict], int]:
    nights = []
    current = check_in
    while current < check_out:
        rate, season = nightly_price(
            connection, room_id, current, base_weekday_rate, base_weekend_rate
        )
        nights.append(
            {"date": current.isoformat(), "nightly_rate": rate, "season": season}
        )
        current += timedelta(days=1)
    return nights, sum(night["nightly_rate"] for night in nights)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/auth/providers")
def list_oauth_providers() -> list[dict[str, str | bool]]:
    return [
        {
            "id": provider,
            "name": definition["name"],
            "configured": provider_settings(provider) is not None,
        }
        for provider, definition in PROVIDERS.items()
    ]


@app.get("/api/auth/accounts")
def list_customer_linked_accounts(
    customer: Annotated[dict, Depends(require_customer)],
) -> list[dict[str, str]]:
    with connect_database() as connection:
        rows = connection.execute(
            """
            SELECT provider FROM oauth_identities
            WHERE customer_id = ?
            ORDER BY provider
            """,
            (customer["id"],),
        ).fetchall()
    return [
        {"id": row["provider"], "name": PROVIDERS[row["provider"]]["name"]}
        for row in rows
        if row["provider"] in PROVIDERS
    ]


@app.get("/api/auth/{provider}/start")
def start_oauth(
    provider: str,
    return_to: Literal["booking"] = "booking",
    intent: Literal["login", "link"] = "login",
    customer_session: Annotated[str | None, Cookie()] = None,
) -> RedirectResponse:
    if provider not in PROVIDERS:
        raise HTTPException(status_code=404, detail="지원하지 않는 로그인 제공자입니다.")
    customer = find_customer_session(customer_session)
    if intent == "link" and customer is None:
        raise HTTPException(status_code=401, detail="계정을 연결하려면 먼저 로그인해 주세요.")
    settings = provider_settings(provider)
    if settings is None:
        raise HTTPException(status_code=503, detail="소셜 로그인 설정이 완료되지 않았습니다.")
    state = secrets.token_urlsafe(32)
    with connect_database() as connection:
        connection.execute(
            "DELETE FROM oauth_states WHERE expires_at <= ?", (int(time.time()),)
        )
        connection.execute(
            """
            INSERT INTO oauth_states (
                state_hash, provider, return_to, intent, customer_id, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                opaque_token_hash(state),
                provider,
                return_to,
                intent,
                customer["id"] if intent == "link" else None,
                int(time.time()) + OAUTH_STATE_TTL,
            ),
        )
    response = RedirectResponse(
        authorization_url(provider, state, settings["redirect_uri"]),
        status_code=302,
    )
    secure_cookie = os.environ.get("CUSTOMER_COOKIE_SECURE", "").lower() in {
        "1",
        "true",
        "yes",
    }
    response.set_cookie(
        key=oauth_state_cookie_name(state),
        value=state,
        max_age=OAUTH_STATE_TTL,
        httponly=True,
        secure=secure_cookie,
        samesite="lax",
        path=f"/api/auth/{provider}/callback",
    )
    return response


@app.get("/api/auth/{provider}/callback")
def finish_oauth(
    request: Request,
    provider: str,
    state: str,
    code: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    if provider not in PROVIDERS:
        raise HTTPException(status_code=404, detail="지원하지 않는 로그인 제공자입니다.")
    state_cookie_name = oauth_state_cookie_name(state)
    state_cookie = request.cookies.get(state_cookie_name)
    if not state_cookie or not hmac.compare_digest(state_cookie, state):
        raise HTTPException(status_code=400, detail="로그인 요청이 만료되었거나 유효하지 않습니다.")
    oauth_state = consume_oauth_state(state, provider)
    return_to = oauth_state["return_to"]
    secure_cookie = os.environ.get("CUSTOMER_COOKIE_SECURE", "").lower() in {
        "1",
        "true",
        "yes",
    }

    def redirect_after_login(result: str) -> RedirectResponse:
        redirect = frontend_auth_redirect(return_to, result)
        redirect.delete_cookie(
            key=state_cookie_name,
            path=f"/api/auth/{provider}/callback",
            secure=secure_cookie,
            httponly=True,
            samesite="lax",
        )
        return redirect

    if error:
        return redirect_after_login(
            "auth_error=cancelled" if error == "access_denied" else "auth_error=provider",
        )
    if not code:
        return redirect_after_login("auth_error=provider")
    settings = provider_settings(provider)
    if settings is None:
        return redirect_after_login("auth_error=configuration")
    try:
        profile = exchange_code(provider, code, state, settings["redirect_uri"])
        if oauth_state["intent"] == "link":
            customer = find_customer_session(request.cookies.get(CUSTOMER_SESSION_COOKIE))
            if customer is None or customer["id"] != oauth_state["customer_id"]:
                return redirect_after_login("auth_error=link_session")
            link_customer_identity(provider, profile, customer["id"])
            return redirect_after_login("auth=linked")
        token, _ = save_customer_identity(provider, profile)
    except OAuthAccountAlreadyLinked:
        return redirect_after_login("auth_error=already_linked")
    except (OAuthProviderError, sqlite3.Error) as error:
        logger.error(
            "Social login callback failed for provider %s (%s)",
            provider,
            type(error).__name__,
        )
        return redirect_after_login("auth_error=provider")

    response = redirect_after_login("auth=success")
    response.set_cookie(
        key=CUSTOMER_SESSION_COOKIE,
        value=token,
        max_age=CUSTOMER_SESSION_TTL,
        httponly=True,
        secure=secure_cookie,
        samesite="none" if secure_cookie else "lax",
        path="/",
    )
    return response


@app.get("/api/auth/me")
def get_customer_auth_status(
    customer_session: Annotated[str | None, Cookie()] = None,
) -> dict:
    customer = find_customer_session(customer_session)
    if customer is None:
        return {"authenticated": False}
    return {"authenticated": True, "id": customer["id"], "name": customer["display_name"]}


@app.post("/api/auth/logout")
def customer_logout(
    response: Response,
    customer_session: Annotated[str | None, Cookie()] = None,
) -> dict[str, str]:
    if customer_session:
        with connect_database() as connection:
            connection.execute(
                "DELETE FROM customer_sessions WHERE token_hash = ?",
                (opaque_token_hash(customer_session),),
            )
    secure_cookie = os.environ.get("CUSTOMER_COOKIE_SECURE", "").lower() in {
        "1",
        "true",
        "yes",
    }
    response.delete_cookie(
        key=CUSTOMER_SESSION_COOKIE,
        path="/",
        secure=secure_cookie,
        httponly=True,
        samesite="none" if secure_cookie else "lax",
    )
    return {"message": "로그아웃되었습니다."}


@app.post("/api/admin/login")
def admin_login(credentials: AdminLoginRequest, response: Response) -> dict[str, str]:
    username = os.environ.get("ADMIN_USERNAME")
    password = os.environ.get("ADMIN_PASSWORD")
    secret = os.environ.get("ADMIN_SESSION_SECRET")
    if not username or not password or not secret:
        raise HTTPException(status_code=503, detail="관리자 인증 설정이 완료되지 않았습니다.")
    username_matches = hmac.compare_digest(credentials.username, username)
    password_matches = hmac.compare_digest(credentials.password, password)
    if not (username_matches and password_matches):
        raise HTTPException(status_code=401, detail="아이디 또는 비밀번호가 올바르지 않습니다.")

    secure_cookie = os.environ.get("ADMIN_COOKIE_SECURE", "").lower() in {"1", "true", "yes"}
    response.set_cookie(
        key=ADMIN_SESSION_COOKIE,
        value=create_admin_session(username, secret),
        max_age=ADMIN_SESSION_TTL,
        httponly=True,
        secure=secure_cookie,
        samesite="none" if secure_cookie else "lax",
        path="/api/admin",
    )
    return {"message": "로그인되었습니다."}


@app.post("/api/admin/logout")
def admin_logout(response: Response) -> dict[str, str]:
    response.delete_cookie(
        key=ADMIN_SESSION_COOKIE,
        path="/api/admin",
        secure=os.environ.get("ADMIN_COOKIE_SECURE", "").lower() in {"1", "true", "yes"},
        httponly=True,
        samesite=(
            "none"
            if os.environ.get("ADMIN_COOKIE_SECURE", "").lower() in {"1", "true", "yes"}
            else "lax"
        ),
    )
    return {"message": "로그아웃되었습니다."}


@app.get("/api/admin/reservations")
def list_admin_reservations(
    _: Annotated[str, Depends(require_admin)],
    status: Literal["pending", "confirmed", "rejected", "cancelled"] | None = None,
) -> list[dict]:
    with connect_database() as connection:
        rows = connection.execute(
            """
            SELECT reservations.id, reservations.room_id, rooms.name AS room_name,
                   reservations.guest_name, reservations.phone, reservations.check_in,
                   reservations.check_out, reservations.guests, reservations.request,
                   reservations.status, reservations.created_at,
                   reservations.total_price, reservations.price_breakdown
            FROM reservations
            JOIN rooms ON rooms.id = reservations.room_id
            WHERE (? IS NULL OR reservations.status = ?)
            ORDER BY
                CASE reservations.status WHEN 'pending' THEN 0 ELSE 1 END,
                reservations.created_at DESC, reservations.id DESC
            """,
            (status, status),
        ).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/admin/calendar")
def get_admin_calendar(
    start_date: date,
    end_date: date,
    _: Annotated[str, Depends(require_admin)],
) -> dict:
    if end_date < start_date or (end_date - start_date).days > 62:
        raise HTTPException(status_code=422, detail="조회 기간은 1일 이상 63일 이하여야 합니다.")
    with connect_database() as connection:
        rooms = connection.execute(
            """
            SELECT id, name, nightly_rate, weekday_rate, weekend_rate, capacity
            FROM rooms
            ORDER BY id
            """
        ).fetchall()
        reservations = connection.execute(
            """
            SELECT reservations.id, reservations.room_id, rooms.name AS room_name,
                   reservations.guest_name, reservations.phone, reservations.check_in,
                   reservations.check_out, reservations.guests, reservations.request,
                   reservations.status, reservations.created_at,
                   reservations.total_price, reservations.price_breakdown
            FROM reservations
            JOIN rooms ON rooms.id = reservations.room_id
            WHERE reservations.status IN ('pending', 'confirmed')
              AND reservations.check_in <= ?
              AND reservations.check_out > ?
            ORDER BY reservations.check_in, rooms.id
            """,
            (end_date.isoformat(), start_date.isoformat()),
        ).fetchall()
        room_blocks = connection.execute(
            """
            SELECT room_blocks.id, room_blocks.room_id, rooms.name AS room_name,
                   room_blocks.start_date, room_blocks.end_date, room_blocks.reason
            FROM room_blocks
            JOIN rooms ON rooms.id = room_blocks.room_id
            ORDER BY room_blocks.start_date, rooms.id
            """
        ).fetchall()
        seasonal_rates = connection.execute(
            """
            SELECT seasonal_rates.id, seasonal_rates.room_id, rooms.name AS room_name,
                   seasonal_rates.season, seasonal_rates.start_date,
                   seasonal_rates.end_date, seasonal_rates.nightly_rate,
                   seasonal_rates.weekday_rate, seasonal_rates.weekend_rate
            FROM seasonal_rates
            JOIN rooms ON rooms.id = seasonal_rates.room_id
            ORDER BY seasonal_rates.start_date, rooms.id
            """
        ).fetchall()
    return {
        "rooms": [dict(row) for row in rooms],
        "reservations": [dict(row) for row in reservations],
        "room_blocks": [dict(row) for row in room_blocks],
        "seasonal_rates": [dict(row) for row in seasonal_rates],
    }


@app.get("/api/admin/room-groups")
def list_room_groups(
    _: Annotated[str, Depends(require_admin)],
) -> list[dict]:
    with connect_database() as connection:
        rows = connection.execute(
            """
            SELECT room_groups.id, room_groups.name, room_group_members.room_id,
                   rooms.name AS room_name
            FROM room_groups
            LEFT JOIN room_group_members ON room_group_members.group_id = room_groups.id
            LEFT JOIN rooms ON rooms.id = room_group_members.room_id
            ORDER BY room_groups.created_at, room_groups.id, rooms.id
            """
        ).fetchall()
    groups: dict[str, dict] = {}
    for row in rows:
        group = groups.setdefault(
            row["id"],
            {"id": row["id"], "name": row["name"], "room_ids": [], "room_names": []},
        )
        if row["room_id"] is not None:
            group["room_ids"].append(row["room_id"])
            group["room_names"].append(row["room_name"])
    return list(groups.values())


@app.patch("/api/admin/rooms/{room_id}/base-rate")
def update_room_base_rate(
    room_id: str,
    request: BaseRateRequest,
    _: Annotated[str, Depends(require_admin)],
) -> dict[str, int | str]:
    weekday_rate = request.weekday_rate if request.weekday_rate is not None else request.nightly_rate
    weekend_rate = request.weekend_rate if request.weekend_rate is not None else request.nightly_rate
    legacy_rate = min(weekday_rate, weekend_rate)
    with connect_database() as connection:
        cursor = connection.execute(
            """
            UPDATE rooms
            SET nightly_rate = ?, weekday_rate = ?, weekend_rate = ?
            WHERE id = ?
            """,
            (legacy_rate, weekday_rate, weekend_rate, room_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="객실 정보를 찾을 수 없습니다.")
        room = connection.execute(
            """
            SELECT id, name, nightly_rate, weekday_rate, weekend_rate
            FROM rooms WHERE id = ?
            """,
            (room_id,),
        ).fetchone()
    return dict(room)


@app.get("/api/admin/season-rates")
def list_room_season_rates(
    _: Annotated[str, Depends(require_admin)],
) -> list[dict]:
    with connect_database() as connection:
        rows = connection.execute(
            """
            SELECT room_season_rates.room_id, rooms.name AS room_name,
                   room_season_rates.season, room_season_rates.weekday_rate,
                   room_season_rates.weekend_rate
            FROM room_season_rates
            JOIN rooms ON rooms.id = room_season_rates.room_id
            ORDER BY rooms.id, room_season_rates.season
            """
        ).fetchall()
    return [dict(row) for row in rows]


@app.put("/api/admin/rooms/{room_id}/season-rates/{season}")
def save_room_season_rate(
    room_id: str,
    season: Literal["peak", "shoulder", "off"],
    request: RoomSeasonRateRequest,
    _: Annotated[str, Depends(require_admin)],
) -> dict:
    with connect_database() as connection:
        room = connection.execute(
            "SELECT id, name FROM rooms WHERE id = ?", (room_id,)
        ).fetchone()
        if room is None:
            raise HTTPException(status_code=404, detail="객실 정보를 찾을 수 없습니다.")
        connection.execute(
            """
            INSERT INTO room_season_rates (room_id, season, weekday_rate, weekend_rate)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(room_id, season) DO UPDATE SET
                weekday_rate = excluded.weekday_rate,
                weekend_rate = excluded.weekend_rate
            """,
            (room_id, season, request.weekday_rate, request.weekend_rate),
        )
    return {
        "room_id": room_id,
        "room_name": room["name"],
        "season": season,
        "weekday_rate": request.weekday_rate,
        "weekend_rate": request.weekend_rate,
    }


def save_room_group(group_id: str, group: RoomGroupRequest) -> dict:
    with connect_database() as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            placeholders = ",".join("?" for _ in group.room_ids)
            rooms = connection.execute(
                f"SELECT id FROM rooms WHERE id IN ({placeholders})",
                group.room_ids,
            ).fetchall()
            if len(rooms) != len(group.room_ids):
                raise HTTPException(status_code=404, detail="객실 정보를 찾을 수 없습니다.")

            connection.execute(
                """
                INSERT INTO room_groups (id, name) VALUES (?, ?)
                ON CONFLICT(id) DO UPDATE SET name = excluded.name
                """,
                (group_id, group.name),
            )
            connection.execute(
                "DELETE FROM room_group_members WHERE group_id = ?", (group_id,)
            )
            connection.executemany(
                "INSERT INTO room_group_members (group_id, room_id) VALUES (?, ?)",
                [(group_id, room_id) for room_id in group.room_ids],
            )
            connection.execute("COMMIT")
        except HTTPException:
            connection.execute("ROLLBACK")
            raise
        except sqlite3.Error as error:
            connection.execute("ROLLBACK")
            raise HTTPException(status_code=500, detail="객실 그룹을 저장하지 못했습니다.") from error
    return {"id": group_id, "name": group.name, "room_ids": group.room_ids}


@app.post("/api/admin/room-groups", status_code=201)
def create_room_group(
    group: RoomGroupRequest,
    _: Annotated[str, Depends(require_admin)],
) -> dict:
    return save_room_group(str(uuid.uuid4()), group)


@app.put("/api/admin/room-groups/{group_id}")
def update_room_group(
    group_id: str,
    group: RoomGroupRequest,
    _: Annotated[str, Depends(require_admin)],
) -> dict:
    with connect_database() as connection:
        exists = connection.execute(
            "SELECT 1 FROM room_groups WHERE id = ?", (group_id,)
        ).fetchone()
    if exists is None:
        raise HTTPException(status_code=404, detail="객실 그룹을 찾을 수 없습니다.")
    return save_room_group(group_id, group)


@app.delete("/api/admin/room-groups/{group_id}")
def delete_room_group(
    group_id: str,
    _: Annotated[str, Depends(require_admin)],
) -> dict[str, str]:
    with connect_database() as connection:
        cursor = connection.execute("DELETE FROM room_groups WHERE id = ?", (group_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="객실 그룹을 찾을 수 없습니다.")
    return {"message": "객실 그룹이 삭제되었습니다."}


@app.get("/api/calendar")
def get_public_calendar(
    start_date: date,
    end_date: date,
) -> dict:
    if end_date < start_date or (end_date - start_date).days > 62:
        raise HTTPException(status_code=422, detail="조회 기간은 1일 이상 63일 이하여야 합니다.")
    with connect_database() as connection:
        rooms = connection.execute(
            """
            SELECT id, name, nightly_rate, weekday_rate, weekend_rate, capacity
            FROM rooms
            ORDER BY id
            """
        ).fetchall()
        reservations = connection.execute(
            """
            SELECT room_id, check_in, check_out
            FROM reservations
            WHERE status IN ('pending', 'confirmed')
              AND check_in <= ?
              AND check_out > ?
            """,
            (end_date.isoformat(), start_date.isoformat()),
        ).fetchall()
        room_blocks = connection.execute(
            """
            SELECT id, room_id, start_date, end_date
            FROM room_blocks
            WHERE start_date <= ? AND end_date >= ?
            """,
            (end_date.isoformat(), start_date.isoformat()),
        ).fetchall()
        seasonal_rates = connection.execute(
            """
            SELECT room_id, season, start_date, end_date, nightly_rate,
                   weekday_rate, weekend_rate
            FROM seasonal_rates
            WHERE start_date <= ? AND end_date >= ?
            """,
            (end_date.isoformat(), start_date.isoformat()),
        ).fetchall()
    return {
        "rooms": [dict(row) for row in rooms],
        "reservations": [dict(row) for row in reservations],
        "room_blocks": [dict(row) for row in room_blocks],
        "seasonal_rates": [dict(row) for row in seasonal_rates],
    }


@app.post("/api/admin/seasonal-rates", status_code=201)
def create_seasonal_rate(
    rate: SeasonalRateRequest,
    _: Annotated[str, Depends(require_admin)],
) -> dict:
    if rate.start_date < date.today():
        raise HTTPException(status_code=409, detail="지난 날짜를 포함하는 기간 요금은 등록할 수 없습니다.")
    weekday_rate = rate.weekday_rate if rate.weekday_rate is not None else rate.nightly_rate
    weekend_rate = rate.weekend_rate if rate.weekend_rate is not None else rate.nightly_rate
    legacy_rate = min(weekday_rate, weekend_rate)
    with connect_database() as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            room = connection.execute(
                "SELECT 1 FROM rooms WHERE id = ?", (rate.room_id,)
            ).fetchone()
            if room is None:
                raise HTTPException(status_code=404, detail="객실 정보를 찾을 수 없습니다.")
            overlap = connection.execute(
                """
                SELECT 1 FROM seasonal_rates
                WHERE room_id = ? AND start_date <= ? AND end_date >= ?
                LIMIT 1
                """,
                (rate.room_id, rate.end_date.isoformat(), rate.start_date.isoformat()),
            ).fetchone()
            if overlap:
                raise HTTPException(status_code=409, detail="같은 객실의 시즌 요금 기간이 겹칩니다.")
            cursor = connection.execute(
                """
                INSERT INTO seasonal_rates (
                    room_id, season, start_date, end_date, nightly_rate,
                    weekday_rate, weekend_rate
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rate.room_id,
                    rate.season,
                    rate.start_date.isoformat(),
                    rate.end_date.isoformat(),
                    legacy_rate,
                    weekday_rate,
                    weekend_rate,
                ),
            )
            row = connection.execute(
                """
                SELECT seasonal_rates.id, seasonal_rates.room_id, rooms.name AS room_name,
                       seasonal_rates.season, seasonal_rates.start_date,
                       seasonal_rates.end_date, seasonal_rates.nightly_rate,
                       seasonal_rates.weekday_rate, seasonal_rates.weekend_rate
                FROM seasonal_rates
                JOIN rooms ON rooms.id = seasonal_rates.room_id
                WHERE seasonal_rates.id = ?
                """,
                (cursor.lastrowid,),
            ).fetchone()
            connection.execute("COMMIT")
        except HTTPException:
            connection.execute("ROLLBACK")
            raise
        except sqlite3.Error as error:
            connection.execute("ROLLBACK")
            raise HTTPException(status_code=500, detail="시즌 요금을 저장하지 못했습니다.") from error
    return dict(row)


@app.post("/api/admin/seasonal-rates/bulk", status_code=201)
def create_bulk_seasonal_rates(
    request: BulkSeasonalRateRequest,
    _: Annotated[str, Depends(require_admin)],
) -> dict[str, int]:
    if request.start_date < date.today():
        raise HTTPException(status_code=409, detail="지난 날짜를 포함하는 기간 요금은 등록할 수 없습니다.")
    with connect_database() as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            placeholders = ",".join("?" for _ in request.room_ids)
            existing = connection.execute(
                f"SELECT id, name FROM rooms WHERE id IN ({placeholders})",
                request.room_ids,
            ).fetchall()
            if len(existing) != len(request.room_ids):
                raise HTTPException(status_code=404, detail="객실 정보를 찾을 수 없습니다.")
            if request.pricing_mode == "registered":
                registered_rates = connection.execute(
                    f"""
                    SELECT room_id, weekday_rate, weekend_rate
                    FROM room_season_rates
                    WHERE room_id IN ({placeholders}) AND season = ?
                    """,
                    (*request.room_ids, request.season),
                ).fetchall()
                rates_by_room = {row["room_id"]: row for row in registered_rates}
                missing = [
                    room["name"] for room in existing if room["id"] not in rates_by_room
                ]
                if missing:
                    season_names = {
                        "peak": "성수기",
                        "shoulder": "준성수기",
                        "off": "비수기",
                    }
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"{season_names[request.season]} 등록 요금이 없는 객실이 있습니다: "
                            f"{', '.join(missing)}. 기본 요금 화면에서 먼저 설정해 주세요."
                        ),
                    )
                rates_to_apply = [
                    (
                        room_id,
                        rates_by_room[room_id]["weekday_rate"],
                        rates_by_room[room_id]["weekend_rate"],
                    )
                    for room_id in request.room_ids
                ]
            else:
                weekday_rate = (
                    request.weekday_rate
                    if request.weekday_rate is not None
                    else request.nightly_rate
                )
                weekend_rate = (
                    request.weekend_rate
                    if request.weekend_rate is not None
                    else request.nightly_rate
                )
                if weekday_rate is None or weekend_rate is None:
                    raise HTTPException(
                        status_code=422,
                        detail="주중과 주말 요금을 각각 입력해 주세요.",
                    )
                rates_to_apply = [
                    (room_id, weekday_rate, weekend_rate) for room_id in request.room_ids
                ]
            overlap = connection.execute(
                f"""
                SELECT 1 FROM seasonal_rates
                WHERE room_id IN ({placeholders}) AND start_date <= ? AND end_date >= ?
                LIMIT 1
                """,
                (*request.room_ids, request.end_date.isoformat(), request.start_date.isoformat()),
            ).fetchone()
            if overlap:
                raise HTTPException(
                    status_code=409,
                    detail="선택한 객실 중 하나 이상의 기간 요금이 기존 요금과 겹칩니다.",
                )
            connection.executemany(
                """
                INSERT INTO seasonal_rates (
                    room_id, season, start_date, end_date, nightly_rate,
                    weekday_rate, weekend_rate
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        room_id,
                        request.season,
                        request.start_date.isoformat(),
                        request.end_date.isoformat(),
                        min(weekday_rate, weekend_rate),
                        weekday_rate,
                        weekend_rate,
                    )
                    for room_id, weekday_rate, weekend_rate in rates_to_apply
                ],
            )
            connection.execute("COMMIT")
        except HTTPException:
            connection.execute("ROLLBACK")
            raise
        except sqlite3.Error as error:
            connection.execute("ROLLBACK")
            raise HTTPException(status_code=500, detail="기간 요금을 저장하지 못했습니다.") from error
    return {"created_count": len(request.room_ids)}


@app.delete("/api/admin/seasonal-rates/{rate_id}")
def delete_seasonal_rate(
    rate_id: int,
    _: Annotated[str, Depends(require_admin)],
) -> dict[str, str]:
    with connect_database() as connection:
        rate = connection.execute(
            "SELECT end_date FROM seasonal_rates WHERE id = ?", (rate_id,)
        ).fetchone()
        if rate is None:
            raise HTTPException(status_code=404, detail="시즌 요금을 찾을 수 없습니다.")
        if rate["end_date"] < date.today().isoformat():
            raise HTTPException(status_code=409, detail="이미 지난 기간의 요금은 변경하거나 삭제할 수 없습니다.")
        cursor = connection.execute("DELETE FROM seasonal_rates WHERE id = ?", (rate_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="시즌 요금을 찾을 수 없습니다.")
    return {"message": "시즌 요금이 삭제되었습니다."}


@app.post("/api/admin/room-blocks", status_code=201)
def create_room_block(
    block: RoomBlockRequest,
    _: Annotated[str, Depends(require_admin)],
) -> dict:
    with connect_database() as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            room = connection.execute(
                "SELECT 1 FROM rooms WHERE id = ?", (block.room_id,)
            ).fetchone()
            if room is None:
                raise HTTPException(status_code=404, detail="객실 정보를 찾을 수 없습니다.")
            existing_reservation = connection.execute(
                """
                SELECT 1 FROM reservations
                WHERE room_id = ?
                  AND status IN ('pending', 'confirmed')
                  AND check_in <= ?
                  AND check_out > ?
                LIMIT 1
                """,
                (
                    block.room_id,
                    block.end_date.isoformat(),
                    block.start_date.isoformat(),
                ),
            ).fetchone()
            if existing_reservation:
                raise HTTPException(
                    status_code=409,
                    detail="선택한 기간에 신청 중이거나 확정된 예약이 있습니다.",
                )
            cursor = connection.execute(
                """
                INSERT INTO room_blocks (room_id, start_date, end_date, reason)
                VALUES (?, ?, ?, ?)
                """,
                (
                    block.room_id,
                    block.start_date.isoformat(),
                    block.end_date.isoformat(),
                    block.reason.strip(),
                ),
            )
            row = connection.execute(
                """
                SELECT room_blocks.id, room_blocks.room_id, rooms.name AS room_name,
                       room_blocks.start_date, room_blocks.end_date, room_blocks.reason
                FROM room_blocks
                JOIN rooms ON rooms.id = room_blocks.room_id
                WHERE room_blocks.id = ?
                """,
                (cursor.lastrowid,),
            ).fetchone()
            connection.execute("COMMIT")
        except HTTPException:
            connection.execute("ROLLBACK")
            raise
        except sqlite3.Error as error:
            connection.execute("ROLLBACK")
            raise HTTPException(status_code=500, detail="예약 차단을 저장하지 못했습니다.") from error
    return dict(row)


@app.post("/api/admin/room-blocks/bulk", status_code=201)
def create_bulk_room_blocks(
    request: BulkRoomBlockRequest,
    _: Annotated[str, Depends(require_admin)],
) -> dict[str, int]:
    with connect_database() as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            placeholders = ",".join("?" for _ in request.room_ids)
            existing = connection.execute(
                f"SELECT id FROM rooms WHERE id IN ({placeholders})",
                request.room_ids,
            ).fetchall()
            if len(existing) != len(request.room_ids):
                raise HTTPException(status_code=404, detail="객실 정보를 찾을 수 없습니다.")
            reservation = connection.execute(
                f"""
                SELECT 1 FROM reservations
                WHERE room_id IN ({placeholders})
                  AND status IN ('pending', 'confirmed')
                  AND check_in <= ? AND check_out > ?
                LIMIT 1
                """,
                (
                    *request.room_ids,
                    request.end_date.isoformat(),
                    request.start_date.isoformat(),
                ),
            ).fetchone()
            if reservation:
                raise HTTPException(
                    status_code=409,
                    detail="선택한 객실 중 하나 이상에 신청 중이거나 확정된 예약이 있습니다.",
                )
            connection.executemany(
                """
                INSERT INTO room_blocks (room_id, start_date, end_date, reason)
                VALUES (?, ?, ?, ?)
                """,
                [
                    (
                        room_id,
                        request.start_date.isoformat(),
                        request.end_date.isoformat(),
                        request.reason,
                    )
                    for room_id in request.room_ids
                ],
            )
            connection.execute("COMMIT")
        except HTTPException:
            connection.execute("ROLLBACK")
            raise
        except sqlite3.Error as error:
            connection.execute("ROLLBACK")
            raise HTTPException(status_code=500, detail="객실 예약 차단을 저장하지 못했습니다.") from error
    return {"created_count": len(request.room_ids)}


@app.delete("/api/admin/room-blocks/{block_id}")
def delete_room_block(
    block_id: int,
    _: Annotated[str, Depends(require_admin)],
) -> dict[str, str]:
    with connect_database() as connection:
        cursor = connection.execute("DELETE FROM room_blocks WHERE id = ?", (block_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="예약 차단을 찾을 수 없습니다.")
    return {"message": "예약 차단이 해제되었습니다."}


@app.patch("/api/admin/reservations/{reservation_id}")
def update_reservation_status(
    reservation_id: str,
    update: ReservationStatusUpdate,
    _: Annotated[str, Depends(require_admin)],
) -> dict[str, str]:
    allowed_transitions = {
        "pending": {"confirmed", "rejected", "cancelled"},
        "confirmed": {"cancelled"},
        "rejected": set(),
        "cancelled": set(),
    }
    with connect_database() as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            reservation = connection.execute(
                "SELECT status FROM reservations WHERE id = ?", (reservation_id,)
            ).fetchone()
            if reservation is None:
                raise HTTPException(status_code=404, detail="예약 정보를 찾을 수 없습니다.")
            current_status = reservation["status"]
            if update.status != current_status and update.status not in allowed_transitions[current_status]:
                raise HTTPException(
                    status_code=409,
                    detail=f"{current_status} 상태에서는 {update.status} 상태로 변경할 수 없습니다.",
                )
            connection.execute(
                "UPDATE reservations SET status = ? WHERE id = ?",
                (update.status, reservation_id),
            )
            connection.execute("COMMIT")
        except HTTPException:
            connection.execute("ROLLBACK")
            raise
        except sqlite3.Error as error:
            connection.execute("ROLLBACK")
            raise HTTPException(status_code=500, detail="예약 상태를 변경하지 못했습니다.") from error
    return {"id": reservation_id, "status": update.status}


@app.get("/api/rooms")
def list_rooms() -> list[dict]:
    # 객실 화면에서 쓸 정보를 SQLite에서 읽어 JSON 목록으로 돌려줍니다.
    with connect_database() as connection:
        rows = connection.execute(
            """
            SELECT id, name, room_type AS type, description, capacity, nightly_rate,
                   weekday_rate, weekend_rate
            FROM rooms
            ORDER BY id
            """
        ).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/availability")
def check_availability(
    check_in: date,
    check_out: date,
    guests: Annotated[int, Query(ge=1, le=20)] = 2,
) -> list[dict]:
    # 숙박 날짜가 겹치는 신청/확정 예약을 제외한 객실만 반환합니다.
    if check_in < date.today():
        raise HTTPException(status_code=422, detail="지난 날짜는 조회할 수 없습니다.")
    if check_out <= check_in:
        raise HTTPException(status_code=422, detail="체크아웃 날짜는 체크인 날짜보다 뒤여야 합니다.")

    with connect_database() as connection:
        rows = connection.execute(
            """
            SELECT rooms.id, rooms.name, rooms.room_type AS type, rooms.description,
                   rooms.capacity, rooms.nightly_rate, rooms.weekday_rate,
                   rooms.weekend_rate
            FROM rooms
            WHERE rooms.capacity >= ?
              AND NOT EXISTS (
                SELECT 1 FROM reservations
                WHERE reservations.room_id = rooms.id
                  AND reservations.status IN ('pending', 'confirmed')
                  AND reservations.check_in < ?
                  AND reservations.check_out > ?
              )
              AND NOT EXISTS (
                SELECT 1 FROM room_blocks
                WHERE room_blocks.room_id = rooms.id
                  AND room_blocks.start_date < ?
                  AND room_blocks.end_date >= ?
              )
            ORDER BY rooms.id
            """,
            (
                guests,
                check_out.isoformat(),
                check_in.isoformat(),
                check_out.isoformat(),
                check_in.isoformat(),
            ),
        ).fetchall()
        available_rooms = []
        for row in rows:
            room = dict(row)
            nightly_rates, total_price = price_stay(
                connection,
                room["id"],
                check_in,
                check_out,
                room["weekday_rate"] if room["weekday_rate"] is not None else room["nightly_rate"],
                room["weekend_rate"] if room["weekend_rate"] is not None else room["nightly_rate"],
            )
            room["nightly_rates"] = nightly_rates
            room["total_price"] = total_price
            available_rooms.append(room)
    return available_rooms


@app.post("/api/reservations", status_code=201)
def create_reservation(
    reservation: ReservationRequest,
    customer: Annotated[dict, Depends(require_customer)],
) -> dict[str, str | int]:
    with connect_database() as connection:
        try:
            # 한 번에 잠금을 잡고 충돌 확인과 저장을 이어서 해 동시 신청의 중복을 막습니다.
            connection.execute("BEGIN IMMEDIATE")
            room = connection.execute(
                """
                SELECT capacity, nightly_rate, weekday_rate, weekend_rate
                FROM rooms WHERE id = ?
                """,
                (reservation.room_id,),
            ).fetchone()
            if room is None:
                raise HTTPException(status_code=404, detail="객실 정보를 찾을 수 없습니다.")
            if reservation.guests > room["capacity"]:
                raise HTTPException(status_code=422, detail="선택한 객실의 최대 인원을 초과했습니다.")

            conflict = connection.execute(
                """
                SELECT 1 FROM reservations
                WHERE room_id = ?
                  AND status IN ('pending', 'confirmed')
                  AND check_in < ?
                  AND check_out > ?
                LIMIT 1
                """,
                (
                    reservation.room_id,
                    reservation.check_out.isoformat(),
                    reservation.check_in.isoformat(),
                ),
            ).fetchone()
            if conflict:
                raise HTTPException(status_code=409, detail="선택한 날짜에 이미 예약 신청이 있습니다.")

            blocked = connection.execute(
                """
                SELECT 1 FROM room_blocks
                WHERE room_id = ?
                  AND start_date < ?
                  AND end_date >= ?
                LIMIT 1
                """,
                (
                    reservation.room_id,
                    reservation.check_out.isoformat(),
                    reservation.check_in.isoformat(),
                ),
            ).fetchone()
            if blocked:
                raise HTTPException(status_code=409, detail="선택한 날짜에 예약이 차단된 객실입니다.")

            price_breakdown, total_price = price_stay(
                connection,
                reservation.room_id,
                reservation.check_in,
                reservation.check_out,
                room["weekday_rate"] if room["weekday_rate"] is not None else room["nightly_rate"],
                room["weekend_rate"] if room["weekend_rate"] is not None else room["nightly_rate"],
            )
            reservation_id = uuid.uuid4().hex[:10].upper()
            connection.execute(
                """
                INSERT INTO reservations (
                    id, room_id, customer_id, guest_name, phone, check_in, check_out, guests, request,
                    total_price, price_breakdown
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    reservation_id,
                    reservation.room_id,
                    customer["id"],
                    reservation.guest_name,
                    reservation.phone,
                    reservation.check_in.isoformat(),
                    reservation.check_out.isoformat(),
                    reservation.guests,
                    reservation.request.strip(),
                    total_price,
                    json.dumps(price_breakdown, separators=(",", ":")),
                ),
            )
            connection.execute("COMMIT")
        except HTTPException:
            connection.execute("ROLLBACK")
            raise
        except sqlite3.Error as error:
            connection.execute("ROLLBACK")
            raise HTTPException(status_code=500, detail="예약 정보를 저장하지 못했습니다.") from error

    return {"id": reservation_id, "status": "pending", "total_price": total_price}
