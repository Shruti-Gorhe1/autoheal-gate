"""Tests for the Google / Microsoft Entra ID / AWS Cognito sign-in flows.

Mirrors test_auth.py's approach for GitHub: every provider gets the same
shape of test (authorize URL, state handling, error surfacing, session
creation) so a change to the shared oidc.py flow is covered once per
provider rather than only for whichever one someone happened to test by
hand.
"""

from __future__ import annotations

import httpx
import pytest

from app.auth import oidc, session_store
from app.config import settings

PROVIDERS = ["google", "microsoft", "cognito"]


def _config(provider: str) -> oidc.OIDCProviderConfig:
    return {
        "google": oidc.google_config,
        "microsoft": oidc.microsoft_config,
        "cognito": oidc.cognito_config,
    }[provider](settings)


# ------------------------------------------------------------- authorize url


@pytest.mark.parametrize("provider", PROVIDERS)
def test_the_authorize_url_carries_client_id_and_state(provider):
    config = _config(provider)
    url = oidc.authorize_url(config, "state-abc")
    assert f"client_id={config.client_id}" in url
    assert "state=state-abc" in url
    assert "response_type=code" in url


@pytest.mark.parametrize("provider", PROVIDERS)
def test_the_authorize_url_never_contains_the_client_secret(provider):
    config = _config(provider)
    assert config.client_secret not in oidc.authorize_url(config, "s")


@pytest.mark.parametrize("provider", PROVIDERS)
def test_login_redirects_the_browser_to_the_provider(client, provider):
    response = client.get(f"/api/auth/{provider}/login", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"].startswith(_config(provider).authorize_url)


@pytest.mark.parametrize("provider", PROVIDERS)
def test_login_is_rejected_when_the_provider_is_not_configured(client, provider, monkeypatch):
    if provider == "cognito":
        monkeypatch.setattr(settings, "cognito_domain", "")
    else:
        monkeypatch.setattr(settings, f"{provider}_client_id", "")
    response = client.get(f"/api/auth/{provider}/login")
    assert response.status_code == 503


# ------------------------------------------------------------------- state


@pytest.mark.parametrize("provider", PROVIDERS)
def test_the_callback_rejects_a_forged_state(client, provider):
    response = client.get(
        f"/api/auth/{provider}/callback",
        params={"code": "abc", "state": "forged"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert "auth_error" in response.headers["location"]


@pytest.mark.parametrize("provider", PROVIDERS)
def test_the_callback_surfaces_a_provider_error(client, provider, db):
    state = session_store.create_oauth_state(db, redirect_to="/dashboard")
    response = client.get(
        f"/api/auth/{provider}/callback",
        params={"state": state, "error": "access_denied", "error_description": "User cancelled"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert "User+cancelled" in response.headers["location"] or "User%20cancelled" in response.headers["location"]


# --------------------------------------------------------------- full flow


class _FakeOIDCClient:
    """Stands in for httpx.AsyncClient across the token + userinfo calls."""

    def __init__(self, token_response: dict, userinfo_response: dict):
        self._token_response = token_response
        self._userinfo_response = userinfo_response

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def post(self, url, **_kwargs):
        return httpx.Response(200, json=self._token_response, request=httpx.Request("POST", url))

    async def get(self, url, **_kwargs):
        return httpx.Response(200, json=self._userinfo_response, request=httpx.Request("GET", url))


PROVIDER_USERINFO = {
    "google": {
        "sub": "g-12345",
        "email": "ada@example.com",
        "name": "Ada Lovelace",
        "picture": "https://example.com/ada.png",
    },
    "microsoft": {
        "sub": "m-67890",
        "email": "grace@example.com",
        "name": "Grace Hopper",
        "preferred_username": "grace@example.com",
    },
    "cognito": {
        "sub": "c-abcde",
        "email": "margaret@example.com",
        "username": "margaret",
        "name": "Margaret Hamilton",
    },
}


@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_successful_callback_creates_a_user_and_session(client, db, provider, monkeypatch):
    state = session_store.create_oauth_state(db, redirect_to="/dashboard")

    fake_client = _FakeOIDCClient(
        token_response={"access_token": f"{provider}-token-xyz", "scope": "openid email profile"},
        userinfo_response=PROVIDER_USERINFO[provider],
    )
    monkeypatch.setattr(httpx, "AsyncClient", lambda **_: fake_client)

    response = client.get(
        f"/api/auth/{provider}/callback",
        params={"code": "one-time-code", "state": state},
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.headers["location"] == "/dashboard"
    assert settings.session_cookie_name in response.cookies

    # The session actually authenticates against /api/auth/me.
    client.cookies.set(settings.session_cookie_name, response.cookies[settings.session_cookie_name])
    me_response = client.get("/api/auth/me")
    assert me_response.status_code == 200
    body = me_response.json()
    assert body["provider"] == provider
    # A non-GitHub session must never be reported as GitHub-capable.
    assert body["github_token_available"] is False


@pytest.mark.parametrize("provider", PROVIDERS)
def test_the_same_identity_signing_in_twice_reuses_one_user(client, db, provider, monkeypatch):
    fake_client = _FakeOIDCClient(
        token_response={"access_token": "tok-1"},
        userinfo_response=PROVIDER_USERINFO[provider],
    )
    monkeypatch.setattr(httpx, "AsyncClient", lambda **_: fake_client)

    def sign_in_once():
        state = session_store.create_oauth_state(db, redirect_to="/dashboard")
        resp = client.get(
            f"/api/auth/{provider}/callback",
            params={"code": "c", "state": state},
            follow_redirects=False,
        )
        client.cookies.set(settings.session_cookie_name, resp.cookies[settings.session_cookie_name])
        return client.get("/api/auth/me").json()["user"]["id"]

    first_user_id = sign_in_once()
    second_user_id = sign_in_once()
    assert first_user_id == second_user_id


def test_a_non_github_session_cannot_be_used_to_call_github_repos(client, db, monkeypatch):
    fake_client = _FakeOIDCClient(
        token_response={"access_token": "tok-1"},
        userinfo_response=PROVIDER_USERINFO["google"],
    )
    monkeypatch.setattr(httpx, "AsyncClient", lambda **_: fake_client)

    state = session_store.create_oauth_state(db, redirect_to="/dashboard")
    resp = client.get(
        "/api/auth/google/callback",
        params={"code": "c", "state": state},
        follow_redirects=False,
    )
    client.cookies.set(settings.session_cookie_name, resp.cookies[settings.session_cookie_name])

    assert client.get("/api/auth/github/repos").status_code == 403
    assert client.post("/api/auth/api-keys", json={"name": "ci"}).status_code == 403


# ------------------------------------------------------------------ /providers


def test_providers_endpoint_reports_configuration_state(client):
    body = client.get("/api/auth/providers").json()
    for provider in ["github", "google", "microsoft", "cognito"]:
        assert provider in body
        assert body[provider]["configured"] is True  # all set in conftest
        assert body[provider]["login_url"].startswith("/api/auth/")
