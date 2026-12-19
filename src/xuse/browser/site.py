"""Where things are on X's web client. When X changes its page, change this file.

Structure checked on 2026-12-20 against signed-in captures of the home
timeline, the empty post window and the chat start page. X no longer ships
``data-testid`` labels, so elements are found by role and accessible name
first, then by the attributes X puts on its own components. The account's
interface language is English, and every name matched here is the English one.

Not seen yet, so marked where used: a single post's page, the reply window,
attachments in the post window, the notice shown after sending, the signed-out
page. Those locators reuse structure that was seen and match nothing when X
draws the part differently, which stops the action instead of misplacing it.
"""
import json
import re

# X home takes about 12 s to draw through an exit proxy. This is the wait for
# the first useful element after a page load, not for reactions to a click.
PAGE_READY_TIMEOUT_MS = 45_000

# --- Session -----------------------------------------------------------------

# The button shows the signed-in handle as the avatar's alt text and, when the
# sidebar is wide enough, as text. A display name sits in dir="auto", so a name
# written like a handle is never read as one.
READ_MENU_HANDLES = r"""button => [...new Set([
  ...[...button.querySelectorAll('img[alt]')].map(node => node.alt),
  ...[...button.querySelectorAll('span[dir="ltr"]')].map(node => node.textContent),
].map(value => value.trim()).filter(value => /^@[A-Za-z0-9_]{1,15}$/.test(value))
 .map(value => value.slice(1).toLowerCase()))]"""


def account_menu(page):
    """Present only when signed in. The hidden narrow-layout twin is skipped by role."""
    return page.get_by_role("button", name="Account menu", exact=True)


# --- Posts -------------------------------------------------------------------

# One post. Its parts have ids ending in -author, -time, -text and so on, and
# its <article> child has role="none", so only the outer element matches.
CARD = '[role="article"]'
EMBEDDED = '[data-slot="embedded-tweet-frame"]'
EMBEDDED_DESCENDANTS = EMBEDDED + " *, " + CARD + " " + CARD + " *"
_PERMALINK = 'a[id$="-time"]'

ELIGIBLE_CARD = r"""card => {
  if (!card.getClientRects().length || (card.parentElement && card.parentElement.closest(
    '__CARD__, __EMBEDDED__, aside, [role="complementary"], [role="dialog"]'))) return false;
  for (let node=card; node; node=node.parentElement) {
    const style=getComputedStyle(node);
    if (style.display === 'none' || style.visibility === 'hidden' ||
        style.visibility === 'collapse' || style.opacity === '0') return false;
  }
  // X names these parts in every card's aria-labelledby and draws them only
  // for an ad or an unavailable post.
  return ![...card.querySelectorAll('[id$="-promoted"], [id$="-tombstone"]')].some(node =>
    node.closest('__CARD__') === card && !node.closest('__EMBEDDED__'));
}""".replace("__CARD__", CARD).replace("__EMBEDDED__", EMBEDDED)

# The time link is the post's own permalink. Any other /status/ link can belong
# to an embedded post or its media.
SNAPSHOT = r"""card => {
  const own = node => node.closest('__CARD__') === card && !node.closest('__EMBEDDED__');
  const first = selector => [...card.querySelectorAll(selector)].find(own);
  const time = first('__PERMALINK__');
  const permalinks = [...new Set([time && time.getAttribute('href'),
    card.getAttribute('data-href')].filter(Boolean))];
  const text = first('[id$="-text"]');
  // Links are displayed shortened. The full address is in the link's title.
  const expanded = text ? text.cloneNode(true) : null;
  if (expanded) for (const link of expanded.querySelectorAll('a[title^="http"]')) {
    link.textContent = link.title;
  }
  const author = first('[id$="-author"]');
  const handles = author ? [...new Set([...author.querySelectorAll('span[dir="ltr"]')]
    .map(node => node.textContent.trim()).filter(value => /^@[A-Za-z0-9_]{1,15}$/.test(value)))] : [];
  const handle = handles.length === 1 ? handles[0] : null;
  const name = author && author.querySelector('[dir="auto"]');
  const count = action => {
    const button = first(`[data-engagement-action="${action}"] button`);
    if (!button) return null;
    // "13497 Likes. Like" is exact, the visible "13k" is rounded.
    const exact = (button.getAttribute('aria-label') || '').match(/^[0-9][0-9.,]*/);
    return exact ? exact[0] : button.textContent;
  };
  const media = [...card.querySelectorAll('[data-engagement-action="media"] img')].filter(own)
    .map(node => ({type:'image',url:node.src,
      alt_text:node.alt && node.alt !== 'Image' ? node.alt : null}));
  for (const video of card.querySelectorAll('video')) {
    if (own(video)) {
      const src = video.currentSrc || video.src ||
        (video.querySelector('source[src]') || {}).src || null;
      const source = src && src.startsWith('https://') ? src : null;
      media.push({type:'video',url:video.poster || source,poster_url:video.poster || null,
        source_url:source,alt_text:video.getAttribute('aria-label') || null});
    }
  }
  const avatar = handle && [...card.querySelectorAll('img[alt]')]
    .find(node => own(node) && node.alt === handle);
  const analytics = first('a[href$="/analytics"]');
  return {status_url:permalinks.length === 1 ? permalinks[0] : null, permalinks,
    text:text ? text.innerText : '', expanded_text:expanded ? expanded.textContent : '', handle,
    name:name ? name.textContent.trim() || null : null,
    verified:!!(author && author.querySelector('[aria-label="Verified account"]')),
    reply_count:count('reply'),retweet_count:count('retweet'),like_count:count('like'),
    view_count:analytics ? analytics.textContent : null,
    profile_image_url:avatar ? avatar.src : null, media};
}""".replace("__CARD__", CARD).replace("__EMBEDDED__", EMBEDDED).replace("__PERMALINK__", _PERMALINK)

VISIBLE_SNAPSHOT = "card => (" + ELIGIBLE_CARD + ")(card) ? (" + SNAPSHOT + ")(card) : null"


def card_with_permalink(href):
    """Selector for the card whose own permalink is ``href``, never an embedded post's."""
    value = json.dumps(href)
    return (CARD + ":has(" + _PERMALINK + "[href=" + value + "]:not(" + EMBEDDED_DESCENDANTS + ")), "
            + CARD + "[data-href=" + value + "]")


def engagement_button(card, action):
    """A post's own ``reply`` or ``retweet`` (opens the repost menu) button."""
    return card.locator('[data-engagement-action="' + action + '"] button:not(' + EMBEDDED_DESCENDANTS + ")")


# --- Post window -------------------------------------------------------------

# The home page has the same fields inline, outside any dialog.
COMPOSER = '[role="dialog"]:visible:has([data-compose-post-id])'
# The post window says "Post". The reply window has not been seen.
_SUBMIT_NAME = re.compile(r"^(?:Post|Reply)$")


def composer_textbox(composer):
    return composer.locator("[data-compose-post-id]").get_by_role("textbox")


def composer_submit(composer):
    """Switched off through aria-disabled, not the disabled property."""
    return composer.get_by_role("button", name=_SUBMIT_NAME)


def composer_file_input(composer):
    return composer.locator('input[type="file"]')


def composer_previews(composer):
    """Pictures and videos in the window. Attaching a file must add to them."""
    return composer.locator("img, video")


# The region's name carries its keyboard shortcut: "Notifications alt+T". The
# notice inside it has not been seen on this client. It must name the sent post.
SENT_NOTICE = re.compile(r"\bYour (?:post|reply) was sent\b", re.I)
READ_NOTICE = r"""link => {
  const region = link.closest('section');
  const only = region && region.querySelectorAll('a[href*="/status/"]').length === 1 ? region : null;
  return (link.closest('li') || only || {}).innerText || '';
}"""


def notice_links(page):
    return page.get_by_role("region", name=re.compile(r"^Notifications\b")).locator('a[href*="/status/"]:visible')


# --- Chat --------------------------------------------------------------------

_UNREAD_CHATS = re.compile(r"^Chat \(([0-9]+)\+? unread conversations?\)$")


def chat_inbox(page):
    return page.get_by_role("region", name="Inbox", exact=True)


def chat_new_message(inbox):
    return inbox.get_by_role("button", name="New message", exact=True)


def chat_search(inbox):
    return inbox.get_by_role("textbox", name="Search", exact=True)


def chat_link(page):
    return page.get_by_role("navigation", name="Primary", exact=True).locator('a[href="/i/chat"]')


def unread_chats(label):
    """The count in the chat link's name, or None when it shows no count.

    The link reads plain "Chat" both with nothing unread and before the count
    has loaded, so a missing count is unknown, not zero.
    """
    match = _UNREAD_CHATS.fullmatch(label or "")
    return int(match.group(1)) if match else None
