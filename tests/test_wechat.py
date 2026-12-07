"""WeChat client tests against a local mock transport (no network calls)."""

from __future__ import annotations

import json

import httpx
import pytest

from app.services.clock import FixedClock
from app.services.wechat import (
    ClientCredentialTokenProvider,
    HttpWechatClient,
    SendResult,
    StaticAccessTokenProvider,
    StubWechatClient,
    WechatTransportError,
)
from tests.support import NOW

BASE = "https://wechat.example.invalid"


def test_static_token_provider_returns_the_token() -> None:
    assert StaticAccessTokenProvider("token-1").get_token() == "token-1"


def test_client_credential_token_is_cached_and_refreshed() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"access_token": f"token-{len(calls)}", "expires_in": 7200})

    clock = FixedClock(NOW)
    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        provider = ClientCredentialTokenProvider("app-id", "app-secret", http, BASE, clock)
        assert provider.get_token() == "token-1"
        assert provider.get_token() == "token-1"
        assert len(calls) == 1
        assert calls[0].url.path == "/cgi-bin/token"
        assert calls[0].url.params["appid"] == "app-id"
        assert calls[0].url.params["secret"] == "app-secret"

        clock.advance(seconds=7100)
        assert provider.get_token() == "token-2"
        assert len(calls) == 2


def test_token_provider_surfaces_platform_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"errcode": 40013, "errmsg": "invalid appid"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        provider = ClientCredentialTokenProvider("app-id", "secret", http, BASE, FixedClock(NOW))
        with pytest.raises(WechatTransportError):
            provider.get_token()


def test_http_client_posts_the_subscribe_message_body() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"errcode": 0, "errmsg": "ok"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        client = HttpWechatClient(StaticAccessTokenProvider("token-abc"), http, base_url=BASE)
        result = client.send(
            openid="openid-1",
            template_id="template-1",
            page="pages/events/detail?event_id=EVT-1",
            data={"thing1": "会员活动"},
        )

    assert result == SendResult(0, "ok")
    request = captured[0]
    assert request.method == "POST"
    assert request.url.path == "/cgi-bin/message/subscribe/send"
    assert request.url.params["access_token"] == "token-abc"
    body = json.loads(request.content)
    assert body["touser"] == "openid-1"
    assert body["template_id"] == "template-1"
    assert body["page"] == "pages/events/detail?event_id=EVT-1"
    assert body["data"] == {"thing1": {"value": "会员活动"}}
    assert body["miniprogram_state"] == "formal"


def test_http_client_returns_wechat_error_codes() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"errcode": 43101, "errmsg": "user refuse"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        client = HttpWechatClient(StaticAccessTokenProvider("token"), http, base_url=BASE)
        result = client.send(openid="o", template_id="t", page="pages/x", data={})

    assert result.errcode == 43101


def test_http_client_maps_network_errors_to_transport_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        client = HttpWechatClient(StaticAccessTokenProvider("token"), http, base_url=BASE)
        with pytest.raises(WechatTransportError):
            client.send(openid="o", template_id="t", page="pages/x", data={})


def test_http_client_maps_non_200_to_transport_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, text="gateway")

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        client = HttpWechatClient(StaticAccessTokenProvider("token"), http, base_url=BASE)
        with pytest.raises(WechatTransportError):
            client.send(openid="o", template_id="t", page="pages/x", data={})


def test_stub_client_records_calls_without_network() -> None:
    stub = StubWechatClient()
    result = stub.send(openid="o", template_id="t", page="pages/x", data={"thing1": "value"})
    assert result.ok
    assert stub.calls[0]["template_id"] == "t"
