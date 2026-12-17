import asyncio
import os
import time

import httpx
import pytest
from mcp import Client

from ezamowienia_mcp.client import BzpClient, html_to_text
from ezamowienia_mcp.server import create_server


def notice(i, **kw):
    return {"objectId": f"id{i}", "noticeNumber": f"2026/BZP {i:08d}/01", "noticeType": "ContractNotice",
            "orderObject": f"Dostawa {i}", "organizationName": "Gmina", "htmlBody": "<p>x</p>", **kw}


DATA = [notice(i) for i in range(1, 8)] + [notice(8, orderObject="Remont drogi")]


def handler(request):
    p = dict(request.url.params)
    if request.url.path.endswith("/stats"):
        return httpx.Response(200, json=[{"noticeType": "ContractNotice", "numberOfNotices": 8}])
    rows = DATA
    if "NoticeNumber" in p:
        rows = [n for n in rows if n["noticeNumber"] == p["NoticeNumber"] and n["noticeType"] == p["NoticeType"]]
    if "SearchAfter" in p:
        idx = next(i for i, n in enumerate(rows) if n["objectId"] == p["SearchAfter"])
        rows = rows[idx + 1:]
    return httpx.Response(200, json=rows[: int(p["PageSize"])])


def run(tool, args, http_handler=handler):
    async def go():
        api = BzpClient(base_url="https://bzp.test", min_interval=0,
                        http=httpx.Client(transport=httpx.MockTransport(http_handler)))
        async with Client(create_server(api)) as c:
            return await c.call_tool(tool, args)
    return asyncio.run(go())


def test_search_paginates_with_cursor():
    r = run("search_notices", {"limit": 3}).structured_content
    assert [n["noticeNumber"] for n in r["notices"]] == ["2026/BZP 00000001/01", "2026/BZP 00000002/01",
                                                         "2026/BZP 00000003/01"]
    assert r["next_cursor"] == "id3" and "htmlBody" not in r["notices"][0]
    r2 = run("search_notices", {"limit": 3, "cursor": "id6"}).structured_content
    assert r2["count"] == 2 and r2["next_cursor"] is None


def test_keyword_filters_locally():
    r = run("search_notices", {"keyword": "remont"}).structured_content
    assert r["count"] == 1 and r["notices"][0]["orderObject"] == "Remont drogi"
    assert r["scanned"] == 8 and r["next_cursor"] is None


def test_get_notice_and_stats():
    r = run("get_notice", {"notice_number": "2026/BZP 00000002/01"}).structured_content
    assert r["text"] == "x" and r["orderObject"] == "Dostawa 2"
    assert "error" in run("get_notice", {"notice_number": "2026/BZP 99999999/01",
                                         "notice_type": "ContractNotice"}).structured_content
    assert run("notice_stats", {}).structured_content == {"ContractNotice": 8}


def test_validation_error_is_reported():
    bad = lambda req: httpx.Response(400, json={"errors": {"PageSize": ["za duże"]}})
    assert run("search_notices", {}, bad).is_error


def test_requests_are_spaced_by_min_interval():
    api = BzpClient(base_url="https://bzp.test", min_interval=0.3,
                    http=httpx.Client(transport=httpx.MockTransport(handler)))
    start = time.monotonic()
    for _ in range(3):
        api.stats()
    assert time.monotonic() - start >= 0.6


def test_html_to_text():
    html = "<html><head><style>p{}</style></head><body><h1>Tytuł</h1><p>a&nbsp;b</p><table><tr><td>1</td><td>2</td></tr></table></body></html>"
    assert html_to_text(html) == "Tytuł\n\na b\n\n1 | 2"


@pytest.mark.skipif(not os.environ.get("BZP_LIVE"), reason="set BZP_LIVE=1 to hit the real API")
def test_live():
    async def go():
        async with Client(create_server()) as c:
            s = (await c.call_tool("search_notices", {"limit": 2})).structured_content
            assert s["count"] == 2
            n = (await c.call_tool("get_notice", {"notice_number": s["notices"][0]["noticeNumber"],
                                                  "notice_type": "ContractNotice"})).structured_content
            assert n["text"]
    asyncio.run(go())
