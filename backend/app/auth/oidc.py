"""Shared OpenID Connect authorization-code flow.

Google, Microsoft Entra ID, and AWS Cognito Hosted UI all speak the same
protocol: redirect to an authorize endpoint, receive a one-time ``code`` on
a registered callback URL, exchange it server-to-server for an access token,
then call a ``userinfo`` endpoint to learn who signed in. This module
implements that flow once, against a small per-provider config, the same way
``github_oauth.py`` implements it for GitHub's (non-OIDC) OAuth flow.

Deliberately not implemented: local verification of the ID token's JWT
signature against each provider's JWKS. Every provider below (Google,
Microsoft, Cognito) publishes a `userinfo` endpoint that re-validates the
access token on Google's/Microsoft's/AWS's own servers on every call, which
gives the same guarantee -- "this really is who the provider says it is" --
without adding a JWT/JWKS dependency to the project. The trade-off is one
extra HTTPS round-trip per login, which is negligible next to the redirect
the user just completed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx


class OIDCError(RuntimeError):
    """Raised when a provider rejects an OIDC step."""


@dataclass(frozen=True)
class OIDCProviderConfig:
    name: str  # "google" | "microsoft" | "cognito"
    authorize_url: str
    token_url: str
    userinfo_url: str
    client_id: str
    client_secret: str
    redirect_uri: str
    scope: str
    # Extra query params merged into the authorize request (e.g. Google's
    # "access_type"/"prompt", or none at all for the others).
    extra_authorize_params: dict[str, str] | None = None

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.authorize_url)


def authorize_url(config: OIDCProviderConfig, state: str) -> str:
    """Step 1: the URL the browser is redirected to."""
    params = {
        "response_type": "code",
        "client_id": config.client_id,
        "redirect_uri": config.redirect_uri,
        "scope": config.scope,
        "state": state,
    }
    params.update(config.extra_authorize_params or {})
    return f"{config.authorize_url}?{urlencode(params)}"


async def exchange_code_for_token(config: OIDCProviderConfig, code: str) -> dict[str, Any]:
    """Step 3: swap the one-time code for an access token, server-side."""
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            config.token_url,
            headers={"Accept": "application/json"},
            data={
                "grant_type": "authorization_code",
                "client_id": config.client_id,
                "client_secret": config.client_secret,
                "code": code,
                "redirect_uri": config.redirect_uri,
            },
        )

    if response.status_code >= 400:
        detail = _safe_error_detail(response)
        raise OIDCError(
            f"{config.name} token exchange failed with HTTP {response.status_code}"
            f"{f': {detail}' if detail else ''}."
        )

    payload = response.json()
    if "error" in payload:
        raise OIDCError(payload.get("error_description") or str(payload.get("error")))
    if not payload.get("access_token"):
        raise OIDCError(f"{config.name} did not return an access token.")

    return payload


async def fetch_identity(config: OIDCProviderConfig, access_token: str) -> dict[str, Any]:
    """Step 4: resolve the token to a profile via the provider's userinfo endpoint."""
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            config.userinfo_url,
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
        )

    if response.status_code >= 400:
        raise OIDCError(
            f"Could not read the {config.name} profile (HTTP {response.status_code})."
        )
    return response.json()


def _safe_error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text[:200]
    return payload.get("error_description") or payload.get("error") or str(payload)[:200]


# ---------------------------------------------------------------------------
# Per-provider configuration, built from settings at call time so tests can
# monkeypatch settings without re-importing this module.
# ---------------------------------------------------------------------------


def google_config(settings) -> OIDCProviderConfig:
    return OIDCProviderConfig(
        name="Google",
        authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        userinfo_url="https://openidconnect.googleapis.com/v1/userinfo",
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        redirect_uri=settings.google_callback_url,
        scope=settings.google_oauth_scope,
        # "select_account" avoids silently reusing whichever Google account
        # last happened to be signed into the browser.
        extra_authorize_params={"access_type": "online", "prompt": "select_account"},
    )


def microsoft_config(settings) -> OIDCProviderConfig:
    tenant = settings.microsoft_tenant_id or "common"
    return OIDCProviderConfig(
        name="Microsoft",
        authorize_url=f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize",
        token_url=f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
        userinfo_url="https://graph.microsoft.com/oidc/userinfo",
        client_id=settings.microsoft_client_id,
        client_secret=settings.microsoft_client_secret,
        redirect_uri=settings.microsoft_callback_url,
        scope=settings.microsoft_oauth_scope,
    )


def cognito_config(settings) -> OIDCProviderConfig:
    domain = (settings.cognito_domain or "").rstrip("/")
    parsed = urlparse(domain)
    if parsed.scheme != "https" or not parsed.netloc:
        domain = ""
        authorize_url = ""
        token_url = ""
        userinfo_url = ""
    else:
        authorize_url = f"{domain}/oauth2/authorize"
        token_url = f"{domain}/oauth2/token"
        userinfo_url = f"{domain}/oauth2/userInfo"
    return OIDCProviderConfig(
        name="AWS Cognito",
        authorize_url=authorize_url,
        token_url=token_url,
        userinfo_url=userinfo_url,
        client_id=settings.cognito_client_id,
        client_secret=settings.cognito_client_secret,
        redirect_uri=settings.cognito_callback_url,
        scope=settings.cognito_oauth_scope,
    )


def normalize_profile(provider: str, raw: dict[str, Any]) -> dict[str, Any]:
    """Map each provider's userinfo shape onto one common set of fields.

    Returns ``{"subject", "email", "name", "avatar_url", "login"}``. Google
    and Microsoft's OIDC userinfo endpoints already agree on ``sub``,
    ``email``, ``name``, and (Google only) ``picture``. Cognito's shape
    depends on which standard claims the user pool exposes, so it is read
    more defensively.
    """
    if provider == "google":
        return {
            "subject": raw["sub"],
            "email": raw.get("email"),
            "name": raw.get("name"),
            "avatar_url": raw.get("picture"),
            "login": raw.get("email") or raw.get("name") or raw["sub"],
        }
    if provider == "microsoft":
        return {
            "subject": raw.get("sub") or raw.get("oid"),
            "email": raw.get("email") or raw.get("preferred_username"),
            "name": raw.get("name"),
            "avatar_url": None,  # Graph's OIDC userinfo does not include a photo URL
            "login": raw.get("preferred_username") or raw.get("email") or raw.get("name"),
        }
    if provider == "cognito":
        return {
            "subject": raw.get("sub") or raw.get("username"),
            "email": raw.get("email"),
            "name": raw.get("name") or raw.get("username"),
            "avatar_url": raw.get("picture"),
            "login": raw.get("username") or raw.get("email") or raw.get("sub"),
        }
    raise ValueError(f"Unknown OIDC provider: {provider}")
