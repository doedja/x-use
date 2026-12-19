"""Standalone posts use the one post window, never the inline field behind it."""
import pytest

from xuse.browser.errors import BrowserActionError
from test_messaging_dom import app, native_browser  # noqa: F401
from x_site import INLINE_COMPOSER, card, compose_window, notice, notices

pytestmark = pytest.mark.asyncio(loop_scope="module")
TEXT = "Reviewed standalone post"


def page(window=None, *, behind="", shown=""):
    return "<main>" + INLINE_COMPOSER + behind + "</main>" + notices(shown) + (compose_window() if window is None else window)


async def inline_text(app):
    return await app.page.locator("#inline textarea").input_value()


async def test_post_uses_the_window_and_submits_once(app):
    app.document("/compose/post", page())
    result = await app.adapter.post(TEXT)
    assert result["success"] and result["evidence"]["tweet_id"] == "124"
    assert result["evidence"]["observed"] == "submission_toast_and_new_permalink"
    assert await app.clicks() == 1
    assert await app.page.locator("html").get_attribute("data-submitted-text") == TEXT
    assert await inline_text(app) == ""


async def test_window_drawn_late_is_waited_for(app):
    app.document("/compose/post", page(compose_window(hidden=True)) +
                 "<script>setTimeout(() => document.querySelector('#window').hidden=false, 600)</script>")
    assert (await app.adapter.post(TEXT))["success"]
    assert await app.clicks() == 1


@pytest.mark.parametrize("window,reason", [
    (compose_window() + compose_window(identity="second"), "unsupported_dom"),
    (compose_window().replace("</textarea></div>", '</textarea></div><div data-compose-post-id="post-1"><textarea></textarea></div>'), "unsupported_dom"),
    (compose_window(draft="Human draft"), "composer_not_empty"),
    ("", "unsupported_dom"),
])
async def test_ambiguous_missing_or_used_window_never_types_or_submits(app, window, reason):
    app.document("/compose/post", page(window))
    with pytest.raises(BrowserActionError, match=reason):
        await app.adapter.post(TEXT)
    assert await app.clicks() == 0
    fields = app.page.locator("textarea")
    assert TEXT not in [await fields.nth(index).input_value() for index in range(await fields.count())]


async def test_route_change_after_typing_stops_before_policy_and_submit(app):
    app.document("/compose/post", page(compose_window(on_input="history.replaceState({}, '', '/home');")))
    policy_checks = []
    app.adapter.action_validator = lambda: policy_checks.append(True)
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.post(TEXT)
    assert policy_checks == [] and await app.clicks() == 0


async def test_text_changed_by_the_page_is_left_alone_and_not_sent(app):
    app.document("/compose/post", page(compose_window(on_input="if (field.value === " + repr(TEXT) + ") field.value += ' extra';")))
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.post(TEXT)
    assert await app.clicks() == 0
    assert await app.page.locator("#window textarea").input_value() == TEXT + " extra"


async def test_post_button_that_stays_off_is_not_clicked(app):
    app.adapter.action_confirmation_timeout_ms = 200
    app.document("/compose/post", page(compose_window(on_input="return;").replace(
        "button.setAttribute('aria-disabled', String(!field.value.trim()))", "0")))
    with pytest.raises(BrowserActionError, match="send_disabled"):
        await app.adapter.post(TEXT)
    assert await app.clicks() == 0


@pytest.mark.parametrize("sent,path", [
    ("", "/fixtureowner/status/124"), ("Your post was not sent", "/fixtureowner/status/124"),
    ("Your post was sent", "/fixtureowner/status/123"),
])
async def test_no_new_sent_notice_means_outcome_unknown_after_one_click(app, sent, path):
    app.adapter.action_confirmation_timeout_ms = 300
    shown = notice("Your post was sent", "/fixtureowner/status/123")
    app.document("/compose/post", page(compose_window(sent=sent, sent_path=path), shown=shown))
    with pytest.raises(BrowserActionError, match="outcome_unknown"):
        await app.adapter.post(TEXT)
    assert await app.clicks() == 1


async def test_older_sent_notice_cannot_vouch_for_another_notice(app):
    app.adapter.action_confirmation_timeout_ms = 300
    shown = notice("Your post was sent", "/fixtureowner/status/123")
    app.document("/compose/post", page(compose_window(sent="Someone replied"), shown=shown))
    with pytest.raises(BrowserActionError, match="outcome_unknown"):
        await app.adapter.post(TEXT)


@pytest.mark.parametrize("owner,age_seconds,confirmed", [
    ("fixtureowner", 0, True), ("fixtureowner", 86400, False), ("someoneelse", 0, False),
])
async def test_timeline_card_confirms_only_a_fresh_own_post(app, owner, age_seconds, confirmed):
    """The real card shows links shortened, with the full address in the title."""
    import json
    import time

    identifier = (int((time.time() - age_seconds) * 1000) - 1288834974657) << 22
    text = "Docs are up at https://docs.example.test/start/here today"
    shown = ('<span>Docs are up at </span><span><a href="https://t.co/x" title="https://docs.example.test/start/here/">'
             'docs.example.test/sta…</a></span><span> today</span>')
    added = json.dumps(card(identifier, owner, text_html=shown))
    app.adapter.account = {"self_handles": ["FixtureOwner"]}
    app.adapter.action_confirmation_timeout_ms = 600
    app.document("/compose/post", page(compose_window(
        sent="", on_send=f"document.querySelector('main').insertAdjacentHTML('beforeend', {added});")))
    if confirmed:
        result = await app.adapter.post(text)
        assert result["evidence"]["tweet_id"] == str(identifier)
        assert result["evidence"]["observed"] == "new_own_permalink_and_text"
    else:
        with pytest.raises(BrowserActionError, match="outcome_unknown"):
            await app.adapter.post(text)
    assert await app.clicks() == 1
