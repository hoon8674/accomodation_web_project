import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


PROVIDERS = {
    "kakao": {
        "name": "카카오",
        "client_id_env": "KAKAO_CLIENT_ID",
        "client_secret_env": "KAKAO_CLIENT_SECRET",
        "authorize_url": "https://kauth.kakao.com/oauth/authorize",
        "token_url": "https://kauth.kakao.com/oauth/token",
        "profile_url": "https://kapi.kakao.com/v2/user/me",
    },
    "naver": {
        "name": "네이버",
        "client_id_env": "NAVER_CLIENT_ID",
        "client_secret_env": "NAVER_CLIENT_SECRET",
        "authorize_url": "https://nid.naver.com/oauth2.0/authorize",
        "token_url": "https://nid.naver.com/oauth2.0/token",
        "profile_url": "https://openapi.naver.com/v1/nid/me",
    },
    "google": {
        "name": "Google",
        "client_id_env": "GOOGLE_CLIENT_ID",
        "client_secret_env": "GOOGLE_CLIENT_SECRET",
        "authorize_url": "https://accounts.google.com/o/oauth2/v2/auth",
        "token_url": "https://oauth2.googleapis.com/token",
        "profile_url": "https://openidconnect.googleapis.com/v1/userinfo",
    },
}


class OAuthProviderError(Exception):
    pass


def provider_settings(provider: str) -> dict[str, str] | None:
    definition = PROVIDERS.get(provider)
    api_base_url = os.environ.get("OAUTH_API_BASE_URL", "").rstrip("/")
    if definition is None or not api_base_url:
        return None
    client_id = os.environ.get(definition["client_id_env"], "")
    client_secret = os.environ.get(definition["client_secret_env"], "")
    if not client_id or not client_secret:
        return None
    return {
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": f"{api_base_url}/api/auth/{provider}/callback",
    }


def authorization_url(provider: str, state: str, redirect_uri: str) -> str:
    definition = PROVIDERS[provider]
    settings = provider_settings(provider)
    if settings is None:
        raise OAuthProviderError("Provider is not configured.")
    params = {
        "client_id": settings["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "state": state,
    }
    if provider == "google":
        params.update({"scope": "openid profile", "prompt": "select_account"})
    elif provider == "kakao":
        params["scope"] = "profile_nickname"
    return f"{definition['authorize_url']}?{urlencode(params)}"


def _request_json(url: str, data: bytes | None = None, headers: dict | None = None) -> dict:
    request = Request(url, data=data, headers=headers or {})
    try:
        with urlopen(request, timeout=10) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (
        HTTPError,
        URLError,
        TimeoutError,
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
    ) as error:
        raise OAuthProviderError("The identity provider request failed.") from error
    if not isinstance(result, dict):
        raise OAuthProviderError("The identity provider returned an invalid response.")
    return result


def exchange_code(provider: str, code: str, state: str, redirect_uri: str) -> dict[str, str]:
    definition = PROVIDERS[provider]
    settings = provider_settings(provider)
    if settings is None:
        raise OAuthProviderError("Provider is not configured.")
    token_params = {
        "grant_type": "authorization_code",
        "client_id": settings["client_id"],
        "client_secret": settings["client_secret"],
        "code": code,
        "redirect_uri": redirect_uri,
    }
    if provider == "naver":
        token_params["state"] = state
        token_params.pop("redirect_uri")
        token_url = f"{definition['token_url']}?{urlencode(token_params)}"
        token_response = _request_json(token_url)
    else:
        token_response = _request_json(
            definition["token_url"],
            data=urlencode(token_params).encode("utf-8"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    access_token = token_response.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise OAuthProviderError("The identity provider did not return an access token.")

    profile = _request_json(
        definition["profile_url"],
        headers={"Authorization": "Bear" + "er " + access_token},
    )
    if provider == "kakao":
        subject = profile.get("id")
        account = profile.get("kakao_account") or {}
        account_profile = account.get("profile") if isinstance(account, dict) else None
        nickname = account_profile.get("nickname") if isinstance(account_profile, dict) else None
    elif provider == "naver":
        response = profile.get("response") or {}
        if not isinstance(response, dict):
            response = {}
        subject = response.get("id")
        nickname = response.get("name") or response.get("nickname")
    else:
        subject = profile.get("sub")
        nickname = profile.get("name")

    if subject is None or not str(subject):
        raise OAuthProviderError("The identity provider returned no account identifier.")
    name = nickname.strip() if isinstance(nickname, str) else ""
    return {
        "subject": str(subject),
        "name": name[:100] or PROVIDERS[provider]["name"] + " 사용자",
    }
