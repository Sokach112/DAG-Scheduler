"""Minimal generic OpenID Connect authorization-code flow with PKCE."""

import base64
import hashlib
import re
import secrets
import time
from typing import Dict, Optional
from urllib.parse import urlencode

import httpx

from . import config


_discovery_cache: Dict[str, dict] = {}
_states: Dict[str, dict] = {}
_STATE_TTL = 600


def enabled() -> bool:
    return bool(config.OIDC_ISSUER and config.OIDC_CLIENT_ID)


async def discovery() -> dict:
    issuer = config.OIDC_ISSUER.rstrip("/")
    cached = _discovery_cache.get(issuer)
    if cached is not None and cached.get("_expires", 0) > time.time():
        return cached
    async with httpx.AsyncClient(timeout=12) as client:
        response = await client.get(
            f"{issuer}/.well-known/openid-configuration")
        response.raise_for_status()
        data = response.json()
    data["_expires"] = time.time() + 3600
    _discovery_cache[issuer] = data
    return data


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("ascii")).digest()
    ).decode("ascii").rstrip("=")
    return verifier, challenge


def _cleanup() -> None:
    now = time.time()
    for key, value in list(_states.items()):
        if value["expires"] <= now:
            _states.pop(key, None)


async def authorization_url(frontend_redirect: str = "/") -> str:
    data = await discovery()
    state = secrets.token_urlsafe(24)
    nonce = secrets.token_urlsafe(24)
    verifier, challenge = _pkce()
    _cleanup()
    _states[state] = {
        "nonce": nonce,
        "verifier": verifier,
        "redirect": frontend_redirect or "/",
        "expires": time.time() + _STATE_TTL,
    }
    params = {
        "response_type": "code",
        "client_id": config.OIDC_CLIENT_ID,
        "redirect_uri": config.OIDC_REDIRECT_URI,
        "scope": config.OIDC_SCOPES,
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    separator = "&" if "?" in data["authorization_endpoint"] else "?"
    return f"{data['authorization_endpoint']}{separator}{urlencode(params)}"


async def exchange(code: str, state: str) -> tuple[dict, str]:
    pending = _states.pop(state, None)
    if pending is None or pending["expires"] <= time.time():
        raise ValueError("invalid or expired OIDC state")
    data = await discovery()
    payload = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": config.OIDC_REDIRECT_URI,
        "client_id": config.OIDC_CLIENT_ID,
        "code_verifier": pending["verifier"],
    }
    if config.OIDC_CLIENT_SECRET:
        payload["client_secret"] = config.OIDC_CLIENT_SECRET
    async with httpx.AsyncClient(timeout=15) as client:
        token_response = await client.post(
            data["token_endpoint"], data=payload)
        token_response.raise_for_status()
        tokens = token_response.json()
        userinfo_response = await client.get(
            data["userinfo_endpoint"],
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
        userinfo_response.raise_for_status()
        info = userinfo_response.json()
    if info.get("email_verified") is False:
        raise ValueError("OIDC email is not verified")
    return info, pending["redirect"]


def username_from_email(email: str) -> str:
    base = re.sub(r"[^A-Za-z0-9_.-]+", "-", email.split("@")[0]).strip("-")
    if not base or len(base) < 3:
        base = "sso-user"
    return base[:48].lower()
