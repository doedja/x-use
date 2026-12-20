"""Signed-in check, slow first draw and chat start page on the current web client."""
import asyncio

import pytest

from xuse.browser.errors import BrowserActionError, BrowserBlocked
from xuse.browser.page import XBrowser
from test_messaging_dom import app, native_browser  # noqa: F401
from x_site import account_menu, card

pytestmark = pytest.mark.asyncio(loop_scope="module")


def raw(app, path, body):
    """A document without the account menu FixtureApp adds to every page."""
    app.documents[path] = "<!doctype html><title>Fixture</title>" + body


def later(markup, delay=500):
    return (f"<template>{markup}</template><script>setTimeout(() => document.body.append("
            f"document.querySelector('template').content.cloneNode(true)), {delay})</script>")


@pytest.mark.parametrize("handles", [[], ["FixtureOwner"], ["@other", "@fixtureowner"]])
async def test_signed_in_page_reports_its_handle(app, handles):
    raw(app, "/home", later(account_menu()))
    app.adapter.account = {"self_handles": handles}
    result = await app.adapter.verify_session()
    assert result["success"] and result["evidence"] == {"authenticated_navigation": True, "handle": "fixtureowner"}


async def test_another_signed_in_account_is_refused(app):
    raw(app, "/home", account_menu("someoneelse"))
    app.adapter.account = {"self_handles": ["fixtureowner"]}
    with pytest.raises(BrowserActionError, match="account_mismatch"):
        await app.adapter.verify_session()


@pytest.mark.parametrize("body", [
    "<main>No account menu</main>",
    '<button aria-label="Account menu">No handle</button>',
    '<div hidden>' + account_menu() + '</div><style>[hidden]{display:none}</style>',
    account_menu().replace("</button>", '<span dir="ltr">@someoneelse</span></button>'),
])
async def test_unproven_sign_in_is_not_ready(app, body):
    raw(app, "/home", body)
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.verify_session()


@pytest.mark.parametrize("path", ["/", "/i/flow/login", "/login"])
@pytest.mark.parametrize("delay", [0, 400])
async def test_signed_out_redirect_is_login_required(app, path, delay):
    raw(app, "/home", f"<script>setTimeout(() => history.replaceState({{}}, '', '{path}'), {delay})</script>")
    app.adapter.page_ready_timeout_ms = 20000
    started = asyncio.get_running_loop().time()
    with pytest.raises(BrowserBlocked, match="login_required"):
        await app.adapter.verify_session()
    assert asyncio.get_running_loop().time() - started < 10


async def test_signed_in_page_passing_through_the_root_address_is_not_signed_out(app):
    raw(app, "/home", account_menu() + "<script>history.replaceState({}, '', '/')</script>")
    assert (await app.adapter.verify_session())["success"]


async def test_default_first_wait_allows_a_slow_exit_proxy(app):
    assert XBrowser(app.page).page_ready_timeout_ms == 45000


async def test_posts_drawn_late_are_read(app):
    app.document("/home", later(card("124", text="Late post"), 900))
    assert [tweet.text_content for tweet in await app.adapter.get_home_feed(1)] == ["Late post"]


def chat_page(label="Chat (2 unread conversations)", inbox=True):
    region = '''<section aria-label="Inbox"><button aria-label="New message">+</button>
      <input type="text" placeholder="Search" aria-label="Search"></section>''' if inbox else ""
    return f'''<nav aria-label="Primary"><a aria-label="{label}" href="/i/chat">Chat</a></nav>
      <button aria-label="{label}" hidden>Docked chat</button>
      <main>{region}<section aria-label="Conversation"></section></main>'''


@pytest.mark.parametrize("label,unread", [("Chat (2 unread conversations)", 2), ("Chat", None)])
async def test_chat_status_reads_the_start_page_without_opening_anything(app, label, unread):
    app.document("/i/chat", later(chat_page(label), 300))
    assert await app.adapter.get_chat_status() == {
        "inbox_visible": True, "new_message_available": True, "search_available": True,
        "unread_conversations": unread, "source": "browser_dom"}
    assert app.page.url == "https://x.com/i/chat"


async def test_chat_status_without_an_inbox_fails_closed(app):
    app.document("/i/chat", chat_page(inbox=False))
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.get_chat_status()


async def test_chat_status_stops_at_the_passcode(app):
    app.document("/i/chat", chat_page() + '<input type="password" inputmode="numeric">')
    with pytest.raises(BrowserBlocked, match="pin_required"):
        await app.adapter.get_chat_status()
