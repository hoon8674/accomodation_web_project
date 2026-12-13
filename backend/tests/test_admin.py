from fastapi.testclient import TestClient
from datetime import date, timedelta
import os
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch
import sqlite3

import pytest

from app import config, main, oauth


def configure_admin(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "DATABASE_PATH", tmp_path / "admin-test.sqlite3")
    monkeypatch.setenv("ADMIN_USERNAME", "manager")
    monkeypatch.setenv("ADMIN_PASSWORD", "test-password")
    monkeypatch.setenv("ADMIN_SESSION_SECRET", "test-session-secret-with-enough-entropy")
    monkeypatch.delenv("ADMIN_COOKIE_SECURE", raising=False)
    monkeypatch.setenv("OAUTH_API_BASE_URL", "http://localhost:8000")
    for provider in ("KAKAO", "NAVER", "GOOGLE"):
        monkeypatch.delenv(f"{provider}_CLIENT_ID", raising=False)
        monkeypatch.delenv(f"{provider}_CLIENT_SECRET", raising=False)


def test_backend_dotenv_file_loads_without_overriding_shell_environment(
    monkeypatch, tmp_path
):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "ACCOMO_DOTENV_FILE_VALUE=loaded-from-file\n"
        "ACCOMO_DOTENV_PRECEDENCE=shell-value\n"
        "OAUTH_API_BASE_URL=https://api.example.test\n"
        "KAKAO_CLIENT_ID=test-client-id\n"
        "KAKAO_CLIENT_SECRET=test-client-secret\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("ACCOMO_DOTENV_FILE_VALUE", raising=False)
    monkeypatch.setenv("ACCOMO_DOTENV_PRECEDENCE", "shell-value")
    for key in ("OAUTH_API_BASE_URL", "KAKAO_CLIENT_ID", "KAKAO_CLIENT_SECRET"):
        monkeypatch.delenv(key, raising=False)
    try:
        config.load_backend_environment(env_file)
        assert os.environ["ACCOMO_DOTENV_FILE_VALUE"] == "loaded-from-file"
        assert os.environ["ACCOMO_DOTENV_PRECEDENCE"] == "shell-value"
        assert oauth.provider_settings("kakao") == {
            "client_id": "test-client-id",
            "client_secret": "test-client-secret",
            "redirect_uri": "https://api.example.test/api/auth/kakao/callback",
        }
    finally:
        for key in (
            "ACCOMO_DOTENV_FILE_VALUE",
            "OAUTH_API_BASE_URL",
            "KAKAO_CLIENT_ID",
            "KAKAO_CLIENT_SECRET",
        ):
            os.environ.pop(key, None)


def authenticate_test_customer(client):
    customer_id = "test-customer"
    with main.connect_database() as connection:
        connection.execute(
            "INSERT INTO customers (id, display_name) VALUES (?, ?)",
            (customer_id, "테스트 예약자"),
        )
        session_token = main.create_customer_session(connection, customer_id)
    client.cookies.set(main.CUSTOMER_SESSION_COOKIE, session_token)


def test_customer_reservations_require_social_login(monkeypatch, tmp_path):
    configure_admin(monkeypatch, tmp_path)
    with TestClient(main.app) as client:
        unauthenticated = client.post(
            "/api/reservations",
            json={
                "room_id": "ocean-room-01",
                "guest_name": "예약자",
                "phone": "010-1234-5678",
                "check_in": "2099-05-01",
                "check_out": "2099-05-02",
                "guests": 2,
            },
        )
        assert unauthenticated.status_code == 401
        assert unauthenticated.json()["detail"] == "예약 전 소셜 로그인이 필요합니다."

        assert client.get("/api/auth/me").json() == {"authenticated": False}
        authenticate_test_customer(client)
        authenticated = client.get("/api/auth/me")
        assert authenticated.status_code == 200
        assert authenticated.json()["authenticated"] is True
        reservation = client.post(
            "/api/reservations",
            json={
                "room_id": "ocean-room-01",
                "guest_name": "예약자",
                "phone": "010-1234-5678",
                "check_in": "2099-05-01",
                "check_out": "2099-05-02",
                "guests": 2,
            },
        )
        assert reservation.status_code == 201
        with main.connect_database() as connection:
            saved = connection.execute(
                "SELECT customer_id FROM reservations WHERE id = ?",
                (reservation.json()["id"],),
            ).fetchone()
        assert saved["customer_id"] == "test-customer"


def test_oauth_state_callback_sets_revocable_customer_session(monkeypatch, tmp_path):
    configure_admin(monkeypatch, tmp_path)
    monkeypatch.setenv("KAKAO_CLIENT_ID", "test-kakao-id")
    monkeypatch.setenv("KAKAO_CLIENT_SECRET", "test-kakao-secret")
    with TestClient(main.app) as client:
        assert client.get("/api/auth/providers").json() == [
            {"id": "kakao", "name": "카카오", "configured": True},
            {"id": "naver", "name": "네이버", "configured": False},
            {"id": "google", "name": "Google", "configured": False},
        ]
        start = client.get(
            "/api/auth/kakao/start?return_to=booking",
            follow_redirects=False,
        )
        assert start.status_code == 302
        authorization = urlparse(start.headers["location"])
        assert authorization.netloc == "kauth.kakao.com"
        state = parse_qs(authorization.query)["state"][0]
        state_cookie = main.oauth_state_cookie_name(state)
        state_cookie_value = client.cookies.get(state_cookie)
        assert state_cookie_value == state
        client.cookies.delete(state_cookie)
        missing_browser_state = client.get(
            f"/api/auth/kakao/callback?state={state}&code=mock-code",
            follow_redirects=False,
        )
        assert missing_browser_state.status_code == 400
        client.cookies.set(
            state_cookie,
            state_cookie_value,
            path="/api/auth/kakao/callback",
        )

        with patch.object(
            main,
            "exchange_code",
            return_value={"subject": "kakao-account-1", "name": "소셜 예약자"},
        ) as exchange:
            callback = client.get(
                f"/api/auth/kakao/callback?state={state}&code=mock-code",
                follow_redirects=False,
            )
        exchange.assert_called_once()
        assert callback.status_code == 303
        assert callback.headers["location"].endswith("/#/booking?auth=success")
        assert "httponly" in callback.headers["set-cookie"].lower()
        auth_status = client.get("/api/auth/me").json()
        assert auth_status["authenticated"] is True
        assert auth_status["id"]
        assert auth_status["name"] == "소셜 예약자"

        logout = client.post("/api/auth/logout")
        assert logout.status_code == 200
        assert client.get("/api/auth/me").json() == {"authenticated": False}
        assert (
            client.get(
                f"/api/auth/kakao/callback?state={state}&code=again",
                follow_redirects=False,
            ).status_code
            == 400
        )


def test_oauth_rejects_invalid_or_unconfigured_provider(monkeypatch, tmp_path):
    configure_admin(monkeypatch, tmp_path)
    with TestClient(main.app) as client:
        assert client.get("/api/auth/kakao/start").status_code == 503
        assert client.get("/api/auth/unknown/start").status_code == 404
        invalid_state = client.get(
            "/api/auth/kakao/callback?state=not-issued&code=mock-code",
            follow_redirects=False,
        )
        assert invalid_state.status_code == 400


def test_customer_can_link_another_social_provider_to_existing_account(monkeypatch, tmp_path):
    configure_admin(monkeypatch, tmp_path)
    monkeypatch.setenv("KAKAO_CLIENT_ID", "test-kakao-id")
    monkeypatch.setenv("KAKAO_CLIENT_SECRET", "test-kakao-secret")
    monkeypatch.setenv("NAVER_CLIENT_ID", "test-naver-id")
    monkeypatch.setenv("NAVER_CLIENT_SECRET", "test-naver-secret")
    with TestClient(main.app) as client:
        authenticate_test_customer(client)
        with main.connect_database() as connection:
            connection.execute(
                """
                INSERT INTO oauth_identities (provider, subject, customer_id)
                VALUES ('kakao', 'primary-kakao-id', 'test-customer')
                """
            )

        original_customer = client.get("/api/auth/me").json()
        assert client.get("/api/auth/accounts").json() == [
            {"id": "kakao", "name": "카카오"}
        ]
        start = client.get(
            "/api/auth/naver/start?return_to=booking&intent=link",
            follow_redirects=False,
        )
        assert start.status_code == 302
        state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]

        with patch.object(
            main,
            "exchange_code",
            return_value={"subject": "naver-account-id", "name": "네이버 사용자"},
        ):
            callback = client.get(
                f"/api/auth/naver/callback?state={state}&code=mock-code",
                follow_redirects=False,
            )

        assert callback.status_code == 303
        assert callback.headers["location"].endswith("/#/booking?auth=linked")
        assert client.get("/api/auth/me").json() == original_customer
        assert client.get("/api/auth/accounts").json() == [
            {"id": "kakao", "name": "카카오"},
            {"id": "naver", "name": "네이버"},
        ]


def test_linking_social_account_already_owned_by_another_customer_is_rejected(
    monkeypatch, tmp_path
):
    configure_admin(monkeypatch, tmp_path)
    monkeypatch.setenv("NAVER_CLIENT_ID", "test-naver-id")
    monkeypatch.setenv("NAVER_CLIENT_SECRET", "test-naver-secret")
    with TestClient(main.app) as client:
        authenticate_test_customer(client)
        with main.connect_database() as connection:
            connection.execute(
                "INSERT INTO customers (id, display_name) VALUES (?, ?)",
                ("other-customer", "다른 사용자"),
            )
            connection.execute(
                """
                INSERT INTO oauth_identities (provider, subject, customer_id)
                VALUES ('naver', 'already-owned-id', 'other-customer')
                """
            )

        start = client.get(
            "/api/auth/naver/start?intent=link",
            follow_redirects=False,
        )
        assert start.status_code == 302
        state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
        with patch.object(
            main,
            "exchange_code",
            return_value={"subject": "already-owned-id", "name": "네이버 사용자"},
        ):
            callback = client.get(
                f"/api/auth/naver/callback?state={state}&code=mock-code",
                follow_redirects=False,
            )

        assert callback.status_code == 303
        assert callback.headers["location"].endswith(
            "/#/booking?auth_error=already_linked"
        )
        assert client.get("/api/auth/me").json()["id"] == "test-customer"
        assert client.get("/api/auth/accounts").json() == []


@pytest.mark.parametrize(
    ("provider", "profile", "expected_subject", "expected_name"),
    [
        (
            "kakao",
            {"id": 12345, "kakao_account": {"profile": {"nickname": "카카오 사용자"}}},
            "12345",
            "카카오 사용자",
        ),
        (
            "naver",
            {"response": {"id": "naver-123", "name": "네이버 사용자"}},
            "naver-123",
            "네이버 사용자",
        ),
        (
            "google",
            {"sub": "google-123", "name": "Google 사용자"},
            "google-123",
            "Google 사용자",
        ),
    ],
)
def test_oauth_code_exchange_normalizes_provider_identities(
    monkeypatch, provider, profile, expected_subject, expected_name
):
    prefix = provider.upper()
    monkeypatch.setenv("OAUTH_API_BASE_URL", "https://api.example.test")
    monkeypatch.setenv(f"{prefix}_CLIENT_ID", "test-client-id")
    monkeypatch.setenv(f"{prefix}_CLIENT_SECRET", "test-client-secret")
    with patch.object(
        oauth,
        "_request_json",
        side_effect=[{"access_token": "access-token"}, profile],
    ) as request_json:
        identity = oauth.exchange_code(
            provider,
            "authorization-code",
            "one-time-state",
            f"https://api.example.test/api/auth/{provider}/callback",
        )

    assert identity == {"subject": expected_subject, "name": expected_name}
    assert request_json.call_count == 2
    assert request_json.call_args_list[1].kwargs["headers"]["Authorization"] == (
        "Bear" + "er " + "access-token"
    )
    if provider == "naver":
        token_url = request_json.call_args_list[0].args[0]
        assert "state=one-time-state" in token_url
        assert "redirect_uri" not in token_url
    else:
        token_body = request_json.call_args_list[0].kwargs["data"].decode()
        assert "redirect_uri=" in token_body


def test_admin_reservations_require_authentication(monkeypatch, tmp_path):
    configure_admin(monkeypatch, tmp_path)
    with TestClient(main.app) as client:
        response = client.get("/api/admin/reservations")

    assert response.status_code == 401


def test_admin_can_review_and_update_reservations(monkeypatch, tmp_path):
    configure_admin(monkeypatch, tmp_path)
    with TestClient(main.app) as client:
        authenticate_test_customer(client)
        unauthorized = client.get("/api/admin/reservations")
        assert unauthorized.status_code == 401

        login = client.post(
            "/api/admin/login",
            json={"username": "manager", "password": "test-password"},
        )
        assert login.status_code == 200
        assert "httponly" in login.headers["set-cookie"].lower()

        create = client.post(
            "/api/reservations",
            json={
                "room_id": "ocean-room-01",
                "guest_name": "예약자",
                "phone": "010-1234-5678",
                "check_in": "2099-05-01",
                "check_out": "2099-05-03",
                "guests": 2,
                "request": "늦은 체크인",
            },
        )
        assert create.status_code == 201
        reservation_id = create.json()["id"]

        reservations = client.get("/api/admin/reservations")
        assert reservations.status_code == 200
        assert reservations.json()[0]["guest_name"] == "예약자"
        assert reservations.json()[0]["room_name"] == "오션 테라스"
        availability_params = {
            "check_in": "2099-05-01",
            "check_out": "2099-05-03",
            "guests": 2,
        }
        available_room_ids = {
            room["id"]
            for room in client.get("/api/availability", params=availability_params).json()
        }
        assert "ocean-room-01" not in available_room_ids

        confirmed = client.patch(
            f"/api/admin/reservations/{reservation_id}",
            json={"status": "confirmed"},
        )
        assert confirmed.status_code == 200
        assert confirmed.json()["status"] == "confirmed"
        confirmed_filter = client.get("/api/admin/reservations?status=confirmed")
        assert [reservation["id"] for reservation in confirmed_filter.json()] == [reservation_id]

        rejected_transition = client.patch(
            f"/api/admin/reservations/{reservation_id}",
            json={"status": "rejected"},
        )
        assert rejected_transition.status_code == 409

        cancelled = client.patch(
            f"/api/admin/reservations/{reservation_id}",
            json={"status": "cancelled"},
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"
        available_room_ids = {
            room["id"]
            for room in client.get("/api/availability", params=availability_params).json()
        }
        assert "ocean-room-01" in available_room_ids

        logout = client.post("/api/admin/logout")
        assert logout.status_code == 200
        assert client.get("/api/admin/reservations").status_code == 401


def test_admin_login_rejects_invalid_credentials(monkeypatch, tmp_path):
    configure_admin(monkeypatch, tmp_path)
    with TestClient(main.app) as client:
        response = client.post(
            "/api/admin/login",
            json={"username": "manager", "password": "incorrect"},
        )

    assert response.status_code == 401


def test_admin_can_update_base_room_rates_and_values_persist(monkeypatch, tmp_path):
    configure_admin(monkeypatch, tmp_path)
    with TestClient(main.app) as client:
        unauthorized = client.patch(
            "/api/admin/rooms/ocean-room-01/base-rate",
            json={"nightly_rate": 210000},
        )
        assert unauthorized.status_code == 401

        login = client.post(
            "/api/admin/login",
            json={"username": "manager", "password": "test-password"},
        )
        assert login.status_code == 200

        updated = client.patch(
            "/api/admin/rooms/ocean-room-01/base-rate",
            json={"nightly_rate": 210000},
        )
        assert updated.status_code == 200
        assert updated.json()["nightly_rate"] == 210000
        public_rooms = client.get("/api/rooms").json()
        assert next(room for room in public_rooms if room["id"] == "ocean-room-01")[
            "nightly_rate"
        ] == 210000

        availability = client.get(
            "/api/availability",
            params={
                "check_in": "2099-05-01",
                "check_out": "2099-05-02",
                "guests": 2,
            },
        )
        ocean_room = next(room for room in availability.json() if room["id"] == "ocean-room-01")
        assert ocean_room["total_price"] == 210000

        invalid_rate = client.patch(
            "/api/admin/rooms/ocean-room-01/base-rate",
            json={"nightly_rate": -100},
        )
        assert invalid_rate.status_code == 422
        missing_room = client.patch(
            "/api/admin/rooms/missing-room/base-rate",
            json={"nightly_rate": 100000},
        )
        assert missing_room.status_code == 404

        main.initialize_database()
        after_restart = client.get("/api/rooms").json()
        persisted_room = next(room for room in after_restart if room["id"] == "ocean-room-01")
        assert persisted_room["nightly_rate"] == 210000


def test_weekday_weekend_and_season_rates_are_used_for_each_booking_night(
    monkeypatch, tmp_path
):
    configure_admin(monkeypatch, tmp_path)
    with TestClient(main.app) as client:
        authenticate_test_customer(client)
        login = client.post(
            "/api/admin/login",
            json={"username": "manager", "password": "test-password"},
        )
        assert login.status_code == 200

        base_rates = client.patch(
            "/api/admin/rooms/ocean-room-01/base-rate",
            json={"weekday_rate": 150000, "weekend_rate": 200000},
        )
        assert base_rates.status_code == 200
        assert base_rates.json()["weekday_rate"] == 150000
        assert base_rates.json()["weekend_rate"] == 200000
        assert base_rates.json()["nightly_rate"] == 150000

        friday = date(2099, 6, 1)
        friday += timedelta(days=(4 - friday.weekday()) % 7)
        monday = friday + timedelta(days=3)
        weekend_availability = client.get(
            "/api/availability",
            params={
                "check_in": friday.isoformat(),
                "check_out": monday.isoformat(),
                "guests": 2,
            },
        )
        weekend_room = next(
            room for room in weekend_availability.json() if room["id"] == "ocean-room-01"
        )
        assert [night["nightly_rate"] for night in weekend_room["nightly_rates"]] == [
            200000,
            200000,
            150000,
        ]

        seasonal_start = friday - timedelta(days=1)
        seasonal_end = friday + timedelta(days=2)
        seasonal = client.post(
            "/api/admin/seasonal-rates",
            json={
                "room_id": "ocean-room-01",
                "season": "peak",
                "start_date": seasonal_start.isoformat(),
                "end_date": seasonal_end.isoformat(),
                "weekday_rate": 300000,
                "weekend_rate": 400000,
            },
        )
        assert seasonal.status_code == 201
        seasonal_availability = client.get(
            "/api/availability",
            params={
                "check_in": seasonal_start.isoformat(),
                "check_out": seasonal_end.isoformat(),
                "guests": 2,
            },
        )
        seasonal_room = next(
            room for room in seasonal_availability.json() if room["id"] == "ocean-room-01"
        )
        assert [night["nightly_rate"] for night in seasonal_room["nightly_rates"]] == [
            300000,
            400000,
            400000,
        ]
        assert [night["season"] for night in seasonal_room["nightly_rates"]] == [
            "peak",
            "peak",
            "peak",
        ]
        reservation = client.post(
            "/api/reservations",
            json={
                "room_id": "ocean-room-01",
                "guest_name": "시즌 요금 예약",
                "phone": "010-1234-5678",
                "check_in": seasonal_start.isoformat(),
                "check_out": seasonal_end.isoformat(),
                "guests": 2,
            },
        )
        assert reservation.status_code == 201
        assert reservation.json()["total_price"] == 1100000

        main.initialize_database()
        persisted_room = next(
            room
            for room in client.get("/api/rooms").json()
            if room["id"] == "ocean-room-01"
        )
        assert persisted_room["weekday_rate"] == 150000
        assert persisted_room["weekend_rate"] == 200000


def test_registered_season_rates_apply_to_room_groups_and_custom_rates_remain_available(
    monkeypatch, tmp_path
):
    configure_admin(monkeypatch, tmp_path)
    with TestClient(main.app) as client:
        login = client.post(
            "/api/admin/login",
            json={"username": "manager", "password": "test-password"},
        )
        assert login.status_code == 200

        ocean_template = client.put(
            "/api/admin/rooms/ocean-room-01/season-rates/shoulder",
            json={"weekday_rate": 160000, "weekend_rate": 210000},
        )
        assert ocean_template.status_code == 200
        assert len(client.get("/api/admin/season-rates").json()) == 1

        start = date(2099, 8, 1)
        start += timedelta(days=(3 - start.weekday()) % 7)
        end = start + timedelta(days=3)
        missing_room_template = client.post(
            "/api/admin/seasonal-rates/bulk",
            json={
                "room_ids": ["ocean-room-01", "garden-room-02"],
                "season": "shoulder",
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "pricing_mode": "registered",
            },
        )
        assert missing_room_template.status_code == 409
        assert client.get(
            "/api/admin/calendar",
            params={"start_date": start.isoformat(), "end_date": end.isoformat()},
        ).json()["seasonal_rates"] == []

        garden_template = client.put(
            "/api/admin/rooms/garden-room-02/season-rates/shoulder",
            json={"weekday_rate": 130000, "weekend_rate": 180000},
        )
        assert garden_template.status_code == 200
        applied = client.post(
            "/api/admin/seasonal-rates/bulk",
            json={
                "room_ids": ["ocean-room-01", "garden-room-02"],
                "season": "shoulder",
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "pricing_mode": "registered",
            },
        )
        assert applied.status_code == 201
        assert applied.json()["created_count"] == 2

        availability = client.get(
            "/api/availability",
            params={
                "check_in": start.isoformat(),
                "check_out": end.isoformat(),
                "guests": 2,
            },
        )
        rooms = {room["id"]: room for room in availability.json()}
        assert [night["nightly_rate"] for night in rooms["ocean-room-01"]["nightly_rates"]] == [
            160000,
            210000,
            210000,
        ]
        assert [night["nightly_rate"] for night in rooms["garden-room-02"]["nightly_rates"]] == [
            130000,
            180000,
            180000,
        ]

        custom_start = end + timedelta(days=1)
        custom = client.post(
            "/api/admin/seasonal-rates/bulk",
            json={
                "room_ids": ["ocean-room-01"],
                "season": "peak",
                "start_date": custom_start.isoformat(),
                "end_date": custom_start.isoformat(),
                "pricing_mode": "custom",
                "weekday_rate": 330000,
                "weekend_rate": 440000,
            },
        )
        assert custom.status_code == 201
        applied_rates = client.get(
            "/api/availability",
            params={
                "check_in": custom_start.isoformat(),
                "check_out": (custom_start + timedelta(days=1)).isoformat(),
                "guests": 2,
            },
        ).json()
        assert next(
            room for room in applied_rates if room["id"] == "ocean-room-01"
        )["nightly_rates"][0]["nightly_rate"] == (
            440000 if custom_start.weekday() in (4, 5) else 330000
        )


def test_custom_period_rate_migration_preserves_existing_rates(monkeypatch, tmp_path):
    configure_admin(monkeypatch, tmp_path)
    with sqlite3.connect(main.DATABASE_PATH) as connection:
        connection.execute(
            """
            CREATE TABLE rooms (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                room_type TEXT NOT NULL,
                description TEXT NOT NULL,
                capacity INTEGER NOT NULL,
                nightly_rate INTEGER NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO rooms VALUES (
                'ocean-room-01', '오션 테라스', '바다 전망', '객실', 2, 180000
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE seasonal_rates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id TEXT NOT NULL REFERENCES rooms(id),
                season TEXT NOT NULL CHECK (season IN ('peak', 'shoulder', 'off')),
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                nightly_rate INTEGER NOT NULL CHECK (nightly_rate >= 0),
                CHECK (start_date <= end_date)
            )
            """
        )
        connection.execute(
            """
            INSERT INTO seasonal_rates (room_id, season, start_date, end_date, nightly_rate)
            VALUES ('ocean-room-01', 'peak', '2099-07-01', '2099-07-02', 250000)
            """
        )

    main.initialize_database()
    with sqlite3.connect(main.DATABASE_PATH) as connection:
        preserved = connection.execute(
            """
            SELECT season, nightly_rate, weekday_rate, weekend_rate
            FROM seasonal_rates WHERE start_date = '2099-07-01'
            """
        ).fetchone()
    assert preserved == ("peak", 250000, None, None)

    with TestClient(main.app) as client:
        login = client.post(
            "/api/admin/login",
            json={"username": "manager", "password": "test-password"},
        )
        assert login.status_code == 200
        custom = client.post(
            "/api/admin/seasonal-rates",
            json={
                "room_id": "ocean-room-01",
                "season": "custom",
                "start_date": "2099-08-01",
                "end_date": "2099-08-02",
                "weekday_rate": 310000,
                "weekend_rate": 410000,
            },
        )
        assert custom.status_code == 201
        assert custom.json()["season"] == "custom"


def test_admin_season_rates_and_room_blocks_apply_to_booking(monkeypatch, tmp_path):
    configure_admin(monkeypatch, tmp_path)
    with TestClient(main.app) as client:
        authenticate_test_customer(client)
        login = client.post(
            "/api/admin/login",
            json={"username": "manager", "password": "test-password"},
        )
        assert login.status_code == 200

        rate = client.post(
            "/api/admin/seasonal-rates",
            json={
                "room_id": "ocean-room-01",
                "season": "peak",
                "start_date": "2099-06-01",
                "end_date": "2099-06-02",
                "nightly_rate": 250000,
            },
        )
        assert rate.status_code == 201
        assert rate.json()["nightly_rate"] == 250000
        cors_preflight = client.options(
            f"/api/admin/seasonal-rates/{rate.json()['id']}",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "DELETE",
            },
        )
        assert cors_preflight.status_code == 200
        assert "DELETE" in cors_preflight.headers["access-control-allow-methods"]

        overlapping_rate = client.post(
            "/api/admin/seasonal-rates",
            json={
                "room_id": "ocean-room-01",
                "season": "off",
                "start_date": "2099-06-02",
                "end_date": "2099-06-03",
                "nightly_rate": 100000,
            },
        )
        assert overlapping_rate.status_code == 409

        availability = client.get(
            "/api/availability",
            params={
                "check_in": "2099-06-01",
                "check_out": "2099-06-04",
                "guests": 2,
            },
        )
        ocean_room = next(
            room for room in availability.json() if room["id"] == "ocean-room-01"
        )
        assert ocean_room["total_price"] == 680000
        assert [night["nightly_rate"] for night in ocean_room["nightly_rates"]] == [
            250000,
            250000,
            180000,
        ]

        reservation = client.post(
            "/api/reservations",
            json={
                "room_id": "ocean-room-01",
                "guest_name": "예약자",
                "phone": "010-1234-5678",
                "check_in": "2099-06-01",
                "check_out": "2099-06-04",
                "guests": 2,
                "request": "",
            },
        )
        assert reservation.status_code == 201
        assert reservation.json()["total_price"] == 680000

        calendar = client.get(
            "/api/admin/calendar",
            params={"start_date": "2099-06-01", "end_date": "2099-06-30"},
        )
        assert calendar.status_code == 200
        assert calendar.json()["reservations"][0]["total_price"] == 680000
        assert calendar.json()["seasonal_rates"][0]["season"] == "peak"

        remove_rate = client.delete(
            f"/api/admin/seasonal-rates/{rate.json()['id']}"
        )
        assert remove_rate.status_code == 200
        updated_rate = client.post(
            "/api/admin/seasonal-rates",
            json={
                "room_id": "ocean-room-01",
                "season": "peak",
                "start_date": "2099-06-01",
                "end_date": "2099-06-02",
                "nightly_rate": 300000,
            },
        )
        assert updated_rate.status_code == 201
        preserved_reservation = client.get(
            "/api/admin/calendar",
            params={"start_date": "2099-06-01", "end_date": "2099-06-30"},
        ).json()["reservations"][0]
        assert preserved_reservation["total_price"] == 680000
        assert '"nightly_rate":250000' in preserved_reservation["price_breakdown"]
        next_month_calendar = client.get(
            "/api/admin/calendar",
            params={"start_date": "2099-07-01", "end_date": "2099-07-31"},
        )
        assert next_month_calendar.status_code == 200
        assert any(
            seasonal_rate["id"] == updated_rate.json()["id"]
            for seasonal_rate in next_month_calendar.json()["seasonal_rates"]
        )

        overlapping_block = client.post(
            "/api/admin/room-blocks",
            json={
                "room_id": "ocean-room-01",
                "start_date": "2099-06-03",
                "end_date": "2099-06-04",
                "reason": "점검",
            },
        )
        assert overlapping_block.status_code == 409


def test_room_blocks_prevent_availability_and_reservations(monkeypatch, tmp_path):
    configure_admin(monkeypatch, tmp_path)
    with TestClient(main.app) as client:
        authenticate_test_customer(client)
        login = client.post(
            "/api/admin/login",
            json={"username": "manager", "password": "test-password"},
        )
        assert login.status_code == 200

        block = client.post(
            "/api/admin/room-blocks",
            json={
                "room_id": "garden-room-02",
                "start_date": "2099-07-10",
                "end_date": "2099-07-11",
                "reason": "시설 점검",
            },
        )
        assert block.status_code == 201

        availability = client.get(
            "/api/availability",
            params={
                "check_in": "2099-07-10",
                "check_out": "2099-07-12",
                "guests": 2,
            },
        )
        assert "garden-room-02" not in {
            room["id"] for room in availability.json()
        }

        checkout_on_blocked_date = client.get(
            "/api/availability",
            params={
                "check_in": "2099-07-09",
                "check_out": "2099-07-10",
                "guests": 2,
            },
        )
        assert "garden-room-02" in {
            room["id"] for room in checkout_on_blocked_date.json()
        }

        reservation = client.post(
            "/api/reservations",
            json={
                "room_id": "garden-room-02",
                "guest_name": "예약자",
                "phone": "010-1234-5678",
                "check_in": "2099-07-10",
                "check_out": "2099-07-12",
                "guests": 2,
                "request": "",
            },
        )
        assert reservation.status_code == 409


def test_public_calendar_shows_availability_without_reservation_details(
    monkeypatch, tmp_path
):
    configure_admin(monkeypatch, tmp_path)
    with TestClient(main.app) as client:
        authenticate_test_customer(client)
        reservation = client.post(
            "/api/reservations",
            json={
                "room_id": "ocean-room-01",
                "guest_name": "비공개 예약자",
                "phone": "010-9876-5432",
                "check_in": "2099-08-10",
                "check_out": "2099-08-12",
                "guests": 2,
                "request": "개인 요청",
            },
        )
        assert reservation.status_code == 201

        calendar = client.get(
            "/api/calendar",
            params={"start_date": "2099-08-01", "end_date": "2099-08-31"},
        )

    assert calendar.status_code == 200
    assert calendar.json()["reservations"] == [
        {
            "room_id": "ocean-room-01",
            "check_in": "2099-08-10",
            "check_out": "2099-08-12",
        }
    ]
    assert "guest_name" not in calendar.text
    assert "phone" not in calendar.text
    assert "request" not in calendar.text


def test_admin_room_groups_and_bulk_settings(monkeypatch, tmp_path):
    configure_admin(monkeypatch, tmp_path)
    with TestClient(main.app) as client:
        authenticate_test_customer(client)
        assert client.get("/api/admin/room-groups").status_code == 401
        login = client.post(
            "/api/admin/login",
            json={"username": "manager", "password": "test-password"},
        )
        assert login.status_code == 200

        group = client.post(
            "/api/admin/room-groups",
            json={
                "name": "바다와 정원",
                "room_ids": ["ocean-room-01", "garden-room-02"],
            },
        )
        assert group.status_code == 201
        group_id = group.json()["id"]
        listed_group = client.get("/api/admin/room-groups").json()[0]
        assert listed_group["room_ids"] == ["garden-room-02", "ocean-room-01"]
        assert listed_group["room_names"] == ["가든 스테이", "오션 테라스"]

        updated_group = client.put(
            f"/api/admin/room-groups/{group_id}",
            json={
                "name": "함께 관리",
                "room_ids": ["ocean-room-01", "family-room-03"],
            },
        )
        assert updated_group.status_code == 200
        assert updated_group.json()["name"] == "함께 관리"

        rate = client.post(
            "/api/admin/seasonal-rates/bulk",
            json={
                "room_ids": ["ocean-room-01", "family-room-03"],
                "season": "peak",
                "start_date": "2099-09-01",
                "end_date": "2099-09-03",
                "nightly_rate": 310000,
            },
        )
        assert rate.status_code == 201
        assert rate.json()["created_count"] == 2
        calendar = client.get(
            "/api/admin/calendar",
            params={"start_date": "2099-09-01", "end_date": "2099-09-03"},
        )
        assert len(calendar.json()["seasonal_rates"]) == 2

        overlapping = client.post(
            "/api/admin/seasonal-rates/bulk",
            json={
                "room_ids": ["garden-room-02", "ocean-room-01"],
                "season": "off",
                "start_date": "2099-09-02",
                "end_date": "2099-09-04",
                "nightly_rate": 100000,
            },
        )
        assert overlapping.status_code == 409
        assert len(
            client.get(
                "/api/admin/calendar",
                params={"start_date": "2099-09-01", "end_date": "2099-09-04"},
            ).json()["seasonal_rates"]
        ) == 2

        reservation = client.post(
            "/api/reservations",
            json={
                "room_id": "ocean-room-01",
                "guest_name": "예약자",
                "phone": "010-1234-5678",
                "check_in": "2099-10-10",
                "check_out": "2099-10-12",
                "guests": 2,
                "request": "",
            },
        )
        assert reservation.status_code == 201
        blocked_group = client.post(
            "/api/admin/room-blocks/bulk",
            json={
                "room_ids": ["family-room-03", "ocean-room-01"],
                "start_date": "2099-10-10",
                "end_date": "2099-10-12",
                "reason": "예약 중복 방지",
            },
        )
        assert blocked_group.status_code == 409
        assert client.get(
            "/api/admin/calendar",
            params={"start_date": "2099-10-10", "end_date": "2099-10-12"},
        ).json()["room_blocks"] == []

        block = client.post(
            "/api/admin/room-blocks/bulk",
            json={
                "room_ids": ["garden-room-02", "family-room-03"],
                "start_date": "2099-10-01",
                "end_date": "2099-10-02",
                "reason": "정기 점검",
            },
        )
        assert block.status_code == 201
        assert block.json()["created_count"] == 2

        deleted = client.delete(f"/api/admin/room-groups/{group_id}")
        assert deleted.status_code == 200
        assert client.get("/api/admin/room-groups").json() == []


def test_past_seasonal_rates_cannot_be_created_or_deleted(monkeypatch, tmp_path):
    configure_admin(monkeypatch, tmp_path)
    past_date = main.date.today() - main.timedelta(days=10)
    past_end = past_date + main.timedelta(days=2)
    with TestClient(main.app) as client:
        login = client.post(
            "/api/admin/login",
            json={"username": "manager", "password": "test-password"},
        )
        assert login.status_code == 200

        old_rate = client.post(
            "/api/admin/seasonal-rates",
            json={
                "room_id": "ocean-room-01",
                "season": "off",
                "start_date": past_date.isoformat(),
                "end_date": past_end.isoformat(),
                "nightly_rate": 100000,
            },
        )
        assert old_rate.status_code == 409

        old_bulk_rate = client.post(
            "/api/admin/seasonal-rates/bulk",
            json={
                "room_ids": ["ocean-room-01", "garden-room-02"],
                "season": "off",
                "start_date": past_date.isoformat(),
                "end_date": past_end.isoformat(),
                "nightly_rate": 100000,
            },
        )
        assert old_bulk_rate.status_code == 409

        with main.connect_database() as connection:
            cursor = connection.execute(
                """
                INSERT INTO seasonal_rates (room_id, season, start_date, end_date, nightly_rate)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    "ocean-room-01",
                    "off",
                    past_date.isoformat(),
                    past_end.isoformat(),
                    100000,
                ),
            )
        deletion = client.delete(f"/api/admin/seasonal-rates/{cursor.lastrowid}")
        assert deletion.status_code == 409
        assert client.get(
            "/api/admin/calendar",
            params={"start_date": past_date.isoformat(), "end_date": past_end.isoformat()},
        ).json()["seasonal_rates"][0]["id"] == cursor.lastrowid
