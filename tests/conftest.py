"""테스트는 네트워크를 쓰지 않는다 — 실제 HTTP 요청은 바로 실패시킨다.

목(mock)이 빠진 테스트가 DART(공유 키 일한도)나 네이버로 조용히 나가는 것을 막는다.
pytest-httpx 의 ``httpx_mock`` 을 쓰는 테스트는 그 목이 이 가드보다 나중에 걸려 그대로 동작한다.
"""

from __future__ import annotations

import httpx
import pytest


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    async def refuse(self, request):
        raise RuntimeError(f"테스트에서 실제 네트워크 요청: {request.method} {request.url}")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refuse)
