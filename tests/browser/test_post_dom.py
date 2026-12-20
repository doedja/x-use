"""Post confirmation and reply-composer scoping in intercepted documents."""
import json

import pytest

from xuse.browser.errors import BrowserActionError

from test_messaging_dom import app, native_browser  # noqa: F401 - reuse intercepted browser fixtures
from x_site import INLINE_COMPOSER, card, compose_window, image, notices


pytestmark = pytest.mark.asyncio(loop_scope="module")


SOURCE_TEXT = "The exact original post"
MEDIA_SUFFIX = " \nhttps://\npic.x.com/abc123"


def nested_reply_document(original_id="123", *, ambiguous=None, media=False, preview_text=SOURCE_TEXT,
                          preview_author="person", modal_route=None, preexisting=False, route_after_fill=None,
                          change_preview_after_fill=False, author_extra="", draft="", upload=True,
                          submit="Reply", on_send=""):
    """A post page and its reply window. The window's post preview is modelled
    on a timeline card, with the permalink left out when ``original_id`` is None."""
    preview = card(original_id or "preview", preview_author, preview_text, permalink=original_id is not None,
                   author_extra=author_extra)
    preview = '<div id="preview">' + preview * (2 if ambiguous == "preview" else 1) + '</div>'
    on_input = ""
    if route_after_fill:
        on_input += f"history.pushState({{}}, '', {json.dumps(route_after_fill)});"
    if change_preview_after_fill:
        on_input += "dialog.querySelector('#preview [id$=-text]').textContent='A different post';"
    window = compose_window(identity="reply-modal", hidden=not preexisting, preview=preview, draft=draft,
                            upload=upload, submit=submit, sent="Your reply was sent", sent_path="/person/status/124",
                            on_input=on_input, on_send=on_send)
    duplicate = {
        "dialog": "document.body.appendChild(document.querySelector('#reply-modal').cloneNode(true));",
        "textbox": "const box=document.querySelector('#reply-modal [data-compose-post-id]');box.after(box.cloneNode(true));",
        "button": "const send=document.querySelector('#reply-modal [data-submit]');send.after(send.cloneNode(true));",
    }.get(ambiguous, "")
    route_change = f"history.pushState({{}}, '', {json.dumps(modal_route)});" if modal_route else ""
    original = card("123", text=SOURCE_TEXT, attachments=image("https://x.com/media/original.jpg") if media else "")
    return "<main>" + original + INLINE_COMPOSER + "</main>" + notices() + window + '''<script>
      document.querySelector('main [data-engagement-action=reply] button').addEventListener('click', () => {
        const root=document.documentElement;
        root.dataset.replyClicks=String(Number(root.dataset.replyClicks || 0) + 1);
        document.querySelector('#reply-modal').hidden=false;
        ''' + duplicate + route_change + "});</script>"


async def field_text(app, selector="#reply-modal"):
    return await app.page.locator(selector + " textarea").input_value()


@pytest.mark.parametrize("submit", ["Reply", "Post"])
async def test_reply_types_and_submits_in_the_window_not_the_inline_field(app, submit):
    app.document("/person/status/123", nested_reply_document(submit=submit))
    text = "A reply grounded in the exact original post."
    result = await app.adapter.reply("https://x.com/person/status/123", text)
    assert result["success"] and result["action"] == "reply"
    assert result["evidence"]["tweet_id"] == "124" and result["evidence"]["reply_to"] == "123"
    assert await app.page.locator("html").get_attribute("data-submitted-text") == text
    assert await field_text(app, "#inline") == ""
    assert await app.clicks() == 1


async def test_nested_reply_dialog_requires_exact_original_before_typing_or_submit(app):
    app.document("/person/status/123", nested_reply_document(original_id="1234"))
    with pytest.raises(BrowserActionError, match="tweet_not_found"):
        await app.adapter.reply("https://x.com/person/status/123", "Reviewed reply")
    assert await field_text(app) == ""
    assert await field_text(app, "#inline") == ""
    assert await app.clicks() == 0


@pytest.mark.parametrize("ambiguous", ["dialog", "textbox", "button"])
async def test_ambiguous_reply_controls_fail_before_typing_or_submit(app, ambiguous):
    app.document("/person/status/123", nested_reply_document(ambiguous=ambiguous))
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.reply("https://x.com/person/status/123", "Reviewed reply")
    textboxes = app.page.locator("textarea")
    for index in range(await textboxes.count()):
        assert await textboxes.nth(index).input_value() == ""
    assert await app.clicks() == 0


async def test_reply_keeps_the_final_policy_check_before_submit(app):
    app.document("/person/status/123", nested_reply_document())

    def stop_write():
        raise BrowserActionError("account_locked")

    app.adapter.action_validator = stop_write
    with pytest.raises(BrowserActionError, match="account_locked"):
        await app.adapter.reply("https://x.com/person/status/123", "Reviewed reply")
    assert await field_text(app) == "Reviewed reply"
    assert await app.clicks() == 0


@pytest.mark.parametrize("media,preview_text", [
    (False, SOURCE_TEXT), (False, "The\texact\noriginal post"),
    (True, SOURCE_TEXT + MEDIA_SUFFIX),
])
async def test_new_native_reply_preview_proves_target_without_permalink(app, media, preview_text):
    app.document("/person/status/123", nested_reply_document(original_id=None, media=media,
                 preview_text=preview_text, modal_route="/compose/post"))
    result = await app.adapter.reply("https://x.com/person/status/123", "Reviewed reply")
    assert result["success"] and result["evidence"]["reply_to"] == "123"
    assert await app.page.locator("html").get_attribute("data-submitted-text") == "Reviewed reply"
    assert await field_text(app, "#inline") == ""
    assert await app.clicks() == 1


@pytest.mark.parametrize("changes", [
    {"preview_author": "other"}, {"preview_author": ""},
    {"preview_text": "The exact original..."}, {"preview_text": SOURCE_TEXT + " extra words", "media": True},
    {"preview_text": SOURCE_TEXT + MEDIA_SUFFIX},
    {"preview_text": SOURCE_TEXT + " https://pic.x.com.evil.test/abc", "media": True},
    {"ambiguous": "preview"}, {"modal_route": "/home"},
    {"original_id": "1234", "media": True, "preview_text": SOURCE_TEXT + MEDIA_SUFFIX},
])
async def test_native_preview_fallback_rejects_unproven_target_before_typing(app, changes):
    params = {"original_id": None, "modal_route": "/compose/post", **changes}
    app.document("/person/status/123", nested_reply_document(**params))
    with pytest.raises(BrowserActionError, match="tweet_not_found"):
        await app.adapter.reply("https://x.com/person/status/123", "Reviewed reply")
    assert await field_text(app) == ""
    assert await app.clicks() == 0


async def test_preexisting_modal_is_not_accepted_as_the_new_verified_reply_composer(app):
    app.document("/person/status/123", nested_reply_document(original_id=None, preexisting=True))
    with pytest.raises(BrowserActionError, match="composer_not_empty"):
        await app.adapter.reply("https://x.com/person/status/123", "Reviewed reply")
    assert await app.page.locator("html").get_attribute("data-reply-clicks") is None
    assert await field_text(app) == ""
    assert await app.clicks() == 0


@pytest.mark.parametrize("changes", [{"route_after_fill": "/home"}, {"change_preview_after_fill": True}])
async def test_reply_target_and_route_are_rechecked_immediately_before_submit(app, changes):
    app.document("/person/status/123", nested_reply_document(original_id=None, modal_route="/compose/post", **changes))
    with pytest.raises(BrowserActionError, match="tweet_not_found"):
        await app.adapter.reply("https://x.com/person/status/123", "Reviewed reply")
    assert await field_text(app) == "Reviewed reply"
    assert await app.clicks() == 0


async def test_navigation_during_final_preview_proof_stops_before_policy_and_submit(app):
    app.document("/person/status/123", nested_reply_document(original_id=None, modal_route="/compose/post"))
    verify_target = app.adapter._verify_reply_target
    verifications = 0
    policy_calls = []

    async def navigate_after_final_proof(*args, **kwargs):
        nonlocal verifications
        await verify_target(*args, **kwargs)
        verifications += 1
        if verifications == 2:
            await app.page.evaluate("history.pushState({}, '', '/home')")

    app.adapter._verify_reply_target = navigate_after_final_proof
    app.adapter.action_validator = lambda: policy_calls.append(True)
    with pytest.raises(BrowserActionError, match="tweet_not_found"):
        await app.adapter.reply("https://x.com/person/status/123", "Reviewed reply")
    assert verifications == 2 and policy_calls == []
    assert await app.clicks() == 0


async def test_preview_with_two_author_handles_is_not_author_proof(app):
    app.document("/person/status/123", nested_reply_document(
        original_id=None, modal_route="/compose/post", author_extra='<span dir="ltr">@other</span>'))
    with pytest.raises(BrowserActionError, match="tweet_not_found"):
        await app.adapter.reply("https://x.com/person/status/123", "Reviewed reply")
    assert await field_text(app) == ""
    assert await app.clicks() == 0


async def test_existing_reply_draft_is_preserved_without_submit(app):
    app.document("/person/status/123", nested_reply_document(draft="Existing draft"))
    with pytest.raises(BrowserActionError, match="composer_not_empty"):
        await app.adapter.reply("https://x.com/person/status/123", "Reviewed reply")
    assert await field_text(app) == "Existing draft"
    assert await app.clicks() == 0
