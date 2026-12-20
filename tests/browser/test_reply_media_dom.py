"""Reply attachment uses the same verified native composer as text replies."""
import pytest
from PIL import Image

from xuse.browser.errors import BrowserActionError
from test_post_dom import field_text, nested_reply_document
from test_messaging_dom import app, native_browser  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="module")


async def test_reply_upload_and_exact_text_are_submitted_once(app, tmp_path):
    path = tmp_path / "chart.png"
    Image.new("RGB", (10, 10), "blue").save(path)
    app.document("/person/status/123", nested_reply_document())
    result = await app.adapter.reply("https://x.com/person/status/123", "Context with a chart", media=[str(path)])
    assert result["success"] and result["evidence"]["reply_to"] == "123"
    assert await app.clicks() == 1
    assert await app.page.locator("html").get_attribute("data-upload-count") == "1"
    assert await app.page.locator("html").get_attribute("data-submitted-text") == "Context with a chart"


async def test_missing_reply_attachment_stops_before_typing_or_send(app, tmp_path):
    app.document("/person/status/123", nested_reply_document())
    with pytest.raises(BrowserActionError, match="media_invalid"):
        await app.adapter.reply("https://x.com/person/status/123", "Do not send", media=[str(tmp_path / "missing.png")])
    assert await app.clicks() == 0
    assert await field_text(app) == ""


async def test_attachment_that_never_appears_stops_before_typing_or_send(app, tmp_path, monkeypatch):
    path = tmp_path / "chart.png"
    Image.new("RGB", (10, 10), "blue").save(path)
    app.document("/person/status/123", nested_reply_document().replace("dialog.append(shown);", ""))
    original = app.adapter._until

    async def short(condition, timeout_ms, reason):
        await original(condition, min(timeout_ms, 300), reason)

    monkeypatch.setattr(app.adapter, "_until", short)
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.reply("https://x.com/person/status/123", "Do not send", media=[str(path)])
    assert await field_text(app) == "" and await app.clicks() == 0
