"""Quote posts open X's quote composer from the exact target and keep its media."""
import pytest
from PIL import Image

from xuse.browser.errors import BrowserActionError
from test_messaging_dom import app, native_browser  # noqa: F401
from x_site import card, compose_window, embedded, notices

pytestmark = pytest.mark.asyncio(loop_scope="module")

QUOTED = "https://x.com/person/status/123"


def quote_document(*, preview_author="person", quote_option=True, upload=True):
    """The repost menu is modelled; only its button was seen on the current client."""
    preview = embedded("123", preview_author, "The exact original post") if preview_author else ""
    option = ('<a role="menuitem" href="/compose/post" id="quote-option">Quote</a>'
              if quote_option else "")
    return "<main>" + card("123", text="The exact original post") + "</main>" + notices() + '''
      <div role="menu" id="repost-menu" hidden>
        <div role="menuitem" onclick="document.documentElement.dataset.repostClicks='1';">Repost</div>
        ''' + option + "</div>" + compose_window(identity="quote-modal", hidden=True, preview=preview, upload=upload) + '''
      <script>
        document.querySelector('[data-engagement-action=retweet] button').addEventListener('click', () => {
          document.querySelector('#repost-menu').hidden=false;
        });
        document.querySelector('#quote-option')?.addEventListener('click', event => {
          event.preventDefault();
          document.querySelector('#repost-menu').hidden=true;
          history.pushState({}, '', '/compose/post');
          document.querySelector('#quote-modal').hidden=false;
        });
      </script>'''


async def test_quote_post_submits_text_and_media_in_the_quote_composer(app, tmp_path):
    path = tmp_path / "clip.png"
    Image.new("RGB", (10, 10), "blue").save(path)
    app.document("/person/status/123", quote_document())
    result = await app.adapter.post("My take", media=[str(path)], quote_tweet_url=QUOTED)
    assert result["success"] and result["evidence"]["tweet_id"] == "124"
    assert result["evidence"]["quote_of"] == "123"
    assert await app.clicks() == 1
    html = app.page.locator("html")
    assert await html.get_attribute("data-upload-count") == "1"
    assert await html.get_attribute("data-submitted-text") == "My take"
    assert await html.get_attribute("data-repost-clicks") is None


@pytest.mark.parametrize("preview_author", ["", "other"])
async def test_composer_without_the_quoted_post_stops_before_typing_or_send(app, preview_author):
    app.document("/person/status/123", quote_document(preview_author=preview_author))
    with pytest.raises(BrowserActionError, match="tweet_not_found"):
        await app.adapter.post("My take", quote_tweet_url=QUOTED)
    assert await app.page.locator("#quote-modal textarea").input_value() == ""
    assert await app.clicks() == 0


async def test_missing_file_input_stops_the_quote_before_send(app, tmp_path):
    path = tmp_path / "clip.png"
    Image.new("RGB", (10, 10), "blue").save(path)
    app.document("/person/status/123", quote_document(upload=False))
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.post("My take", media=[str(path)], quote_tweet_url=QUOTED)
    assert await app.clicks() == 0


async def test_repost_menu_without_quote_never_reposts_or_sends(app):
    app.document("/person/status/123", quote_document(quote_option=False))
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.post("My take", quote_tweet_url=QUOTED)
    assert await app.page.locator("html").get_attribute("data-repost-clicks") is None
    assert await app.clicks() == 0
