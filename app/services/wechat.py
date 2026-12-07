"""WeChat subscribeMessage.send client.

Two implementations exist:

* HttpWechatClient talks to the real endpoint with an access token supplied by
  the shared access token component (static env token or client credential).
* StubWechatClient is the deterministic stand-in used when the token component
  is not wired yet (local development, CI). It records every call so tests can
  assert that the platform was, or was not, called.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Protocol

import httpx

from app.services.clock import Clock


class WechatTransportError(RuntimeError):
    """Network level failure; treated like a retryable busy error."""


@dataclass(frozen=True, slots=True)
class SendResult:
    errcode: int | None
    errmsg: str = ""

    @property
    def ok(self) -> bool:
        return self.errcode == 0


class WechatClient(Protocol):
    def send(
        self,
        *,
        openid: str,
        template_id: str,
        page: str,
        data: Mapping[str, str],
        miniprogram_state: str = "formal",
        lang: str = "zh_CN",
    ) -> SendResult: ...


class AccessTokenProvider(Protocol):
    def get_token(self) -> str: ...


class StaticAccessTokenProvider:
    """Token pushed by the shared component through an environment variable."""

    def __init__(self, token: str) -> None:
        self._token = token

    def get_token(self) -> str:
        return self._token


class ClientCredentialTokenProvider:
    """Fallback: fetch and cache a token with the Mini Program credentials."""

    def __init__(
        self,
        app_id: str,
        app_secret: str,
        http: httpx.Client,
        base_url: str,
        clock: Clock,
        ttl_skew_seconds: int = 300,
    ) -> None:
        self._app_id = app_id
        self._app_secret = app_secret
        self._http = http
        self._base_url = base_url.rstrip("/")
        self._clock = clock
        self._ttl_skew = ttl_skew_seconds
        self._token: str | None = None
        self._expires_at: float = 0.0

    def get_token(self) -> str:
        now = self._clock.now().timestamp()
        if self._token is not None and now < self._expires_at:
            return self._token

        response = self._http.get(
            f"{self._base_url}/cgi-bin/token",
            params={
                "grant_type": "client_credential",
                "appid": self._app_id,
                "secret": self._app_secret,
            },
        )
        if response.status_code != 200:
            raise WechatTransportError(f"token_http_{response.status_code}")
        payload = response.json()
        token = payload.get("access_token")
        if not token:
            raise WechatTransportError(f"token_error_{payload.get('errcode')}")
        expires_in = int(payload.get("expires_in", 7200))
        self._token = token
        self._expires_at = now + max(60, expires_in - self._ttl_skew)
        return token


class HttpWechatClient:
    def __init__(
        self,
        token_provider: AccessTokenProvider,
        http: httpx.Client,
        base_url: str = "https://api.weixin.qq.com",
    ) -> None:
        self._tokens = token_provider
        self._http = http
        self._base_url = base_url.rstrip("/")

    def send(
        self,
        *,
        openid: str,
        template_id: str,
        page: str,
        data: Mapping[str, str],
        miniprogram_state: str = "formal",
        lang: str = "zh_CN",
    ) -> SendResult:
        body: dict[str, Any] = {
            "touser": openid,
            "template_id": template_id,
            "page": page,
            "data": {key: {"value": value} for key, value in data.items()},
            "miniprogram_state": miniprogram_state,
            "lang": lang,
        }
        try:
            response = self._http.post(
                f"{self._base_url}/cgi-bin/message/subscribe/send",
                params={"access_token": self._tokens.get_token()},
                json=body,
            )
        except httpx.HTTPError as exc:
            raise WechatTransportError("send_transport_error") from exc

        if response.status_code != 200:
            raise WechatTransportError(f"send_http_{response.status_code}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise WechatTransportError("send_invalid_json") from exc
        errcode = payload.get("errcode")
        if errcode is None:
            raise WechatTransportError("send_missing_errcode")
        return SendResult(errcode=int(errcode), errmsg=str(payload.get("errmsg", "")))


class StubWechatClient:
    """Deterministic stand-in; every call is recorded, nothing leaves the host."""

    def __init__(self, default_errcode: int = 0) -> None:
        self._default_errcode = default_errcode
        self.calls: list[dict[str, Any]] = []

    def send(
        self,
        *,
        openid: str,
        template_id: str,
        page: str,
        data: Mapping[str, str],
        miniprogram_state: str = "formal",
        lang: str = "zh_CN",
    ) -> SendResult:
        self.calls.append(
            {
                "openid": openid,
                "template_id": template_id,
                "page": page,
                "data": dict(data),
                "miniprogram_state": miniprogram_state,
                "lang": lang,
            }
        )
        return SendResult(errcode=self._default_errcode, errmsg="stub")
