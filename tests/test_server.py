import socket
import threading
import time

import anyio
import httpx
import pytest
import uvicorn

from mcp.client.client import Client
from watchmate_mcp.server import create_app, mcp_server

DEMO = {
    "days": [
        {
            "day": "화",
            "pickup": "15:30",
            "parent_arrival": "16:30",
            "slots": [
                {"person": "가 보호자", "status": "확정", "start": "15:30", "end": "16:10"},
                {"person": "나 보호자", "status": "대기", "start": "16:10", "end": "16:30", "note": "아마 갈 수 있어"},
            ],
        }
    ]
}


async def _call(target):
    async with Client(target) as c:
        tools = await c.list_tools()
        assert [t.name for t in tools.tools] == ["find_pickup_gaps"]
        return await c.call_tool("find_pickup_gaps", DEMO)


def _check(result):
    assert not result.is_error
    text = result.content[0].text
    assert text.startswith("**화요일 하원 시간표**")
    assert "> 혹시 오후 4시 10분부터 20분만 더 맡아주실 수 있을까요?" in text
    data = result.structured_content
    assert data["total_gap_minutes"] == 20
    assert data["days"][0]["check_ok"] is True
    assert data["days"][0]["gaps"][0]["recipient"] == "가 보호자"


def test_in_memory_call():
    _check(anyio.run(_call, mcp_server))


def test_bad_status_is_rejected_by_schema():
    async def go():
        async with Client(mcp_server) as c:
            bad = {"days": [{"day": "화", "pickup": "15:30", "parent_arrival": "16:30",
                             "slots": [{"person": "가", "status": "maybe"}]}]}
            return await c.call_tool("find_pickup_gaps", bad)
    assert anyio.run(go).is_error


@pytest.fixture(scope="module")
def http_url():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    config = uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


def test_health(http_url):
    assert httpx.get(f"{http_url}/health").text == "ok"


def test_streamable_http_call(http_url):
    _check(anyio.run(_call, f"{http_url}/mcp"))


def test_unknown_field_is_rejected():
    async def go():
        async with Client(mcp_server) as c:
            typo = {"days": [{"day": "화", "pickup": "15:30", "parent_arrival": "16:30",
                              "slot": [{"person": "가", "status": "확정", "start": "15:30", "end": "16:30"}]}]}
            return await c.call_tool("find_pickup_gaps", typo)
    assert anyio.run(go).is_error


def test_duplicate_day_is_rejected():
    async def go():
        async with Client(mcp_server) as c:
            dup = {"days": [{"day": "화", "pickup": "15:30", "parent_arrival": "16:30"},
                            {"day": "화요일", "pickup": "15:30", "parent_arrival": "16:30"}]}
            return await c.call_tool("find_pickup_gaps", dup)
    res = anyio.run(go)
    assert res.is_error
    assert "같은 요일" in res.content[0].text


def test_public_host_and_origin_headers_are_accepted(http_url):
    body = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                       "clientInfo": {"name": "proxy-test", "version": "0"}}}
    r = httpx.post(
        f"{http_url}/mcp",
        json=body,
        headers={
            "Host": "watchmate.example.com",
            "Origin": "https://builder.be-myagent.ai",
            "Accept": "application/json, text/event-stream",
        },
    )
    assert r.status_code == 200
    assert r.json()["result"]["serverInfo"]["name"] == "watchmate"
