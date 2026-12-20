"""Synthetic pages with the structure and attributes of X's current web client.

Only the structure was taken from the real pages. Every name, handle and text
here is fictional. The reply window's post preview, attachment previews and the
notice after sending are modelled, not observed: see xuse.browser.site.
"""
import html
import json


def _attr(value):
    return html.escape(str(value), quote=True)


def account_menu(handle="fixtureowner"):
    """Two buttons as on X: the narrow layout's one stays hidden on a wide page."""
    avatar = f'<img alt="@{_attr(handle)}" width="20" height="20" src="https://x.com/avatar.jpg">'
    return (f'<button type="button" aria-label="Account menu" style="display:none">{avatar}</button>'
            f'<button type="button" aria-label="Account menu" aria-haspopup="menu" data-slot="xds-menu-trigger">{avatar}</button>')


def image(source, alt="Image", href="/person/status/1/photo/1"):
    return (f'<div data-slot="xds-context-menu-trigger"><a aria-label="Image" data-engagement-action="media" '
            f'href="{href}"><img alt="{_attr(alt)}" src="{source}"></a></div>')


def embedded(identifier, handle="other", text="Embedded text", extra=""):
    """A quoted post. Its <article> has no role attribute and its time is no link."""
    path = f"/{handle}/status/{identifier}"
    return f'''<div data-slot="embedded-tweet-frame" id="_e_{identifier}_" role="link" tabindex="0" data-navigation-stop data-href="{path}">
      <a aria-hidden="true" href="{path}" tabindex="-1"></a><article><div aria-hidden="true"><img alt="@{handle}" src="https://x.com/avatar.jpg"></div>
      <div dir="auto">Quoted person</div><span dir="ltr">@{handle}</span><span id="_e_{identifier}_t">2h</span>
      <div dir="auto" lang="en"><span>{html.escape(text)}</span></div>{extra}</article></div>'''


def card(identifier, handle="person", text=None, *, name="Person", attachments="", controls="", attrs="",
         permalink=True, part="", counts=(3, 1234, 1200), text_html=None, author_extra=""):
    """One post. ``part`` adds X's own optional parts, for example an ad label."""
    key = f"_c_{identifier}_"
    path = f"/{handle}/status/{identifier}"
    body = text_html if text_html is not None else html.escape(f"Post {identifier}" if text is None else text)
    link = f'<a id="{key}-time" href="{path}">8h</a>' if permalink else f'<span id="{key}-time">8h</span>'
    href = f' data-href="{path}"' if permalink else ""
    replies, reposts, likes = counts
    return f'''<div id="{key}" role="article" tabindex="0" data-navigation-stop aria-labelledby="{key}-promoted {key}-author {key}-time {key}-text"{href} {attrs}>
      <article role="none"><div data-post-avatar="true"></div>{part}
      <a tabindex="-1" href="/{handle}"><img draggable="false" alt="@{handle}" width="20" height="20" src="https://x.com/avatar.jpg"></a>
      <div id="{key}-author"><span><a href="/{handle}"><div dir="auto">{html.escape(name)}</div></a>
        <span aria-label="Verified account" role="button"></span>{author_extra}</span>
        <span><a tabindex="-1" href="/{handle}"><span dir="ltr">@{handle}</span></a></span></div>
      <span>{link}</span>
      <div dir="auto" lang="en" style="white-space:pre-wrap"><span id="{key}-text">{body}</span></div>
      <div id="{key}-attachments">{attachments}</div>
      <div role="group" id="{key}-counts">
        <div data-engagement-action="reply"><button type="button" aria-label="{replies} Replies. Reply">{replies}</button></div>
        <div data-engagement-action="retweet"><button type="button" aria-haspopup="menu" aria-label="{reposts} reposts. Repost" aria-pressed="false">1k</button></div>
        <div data-engagement-action="like"><button type="button" aria-label="{likes} Likes. Like" aria-pressed="false">1k</button></div>
        {controls}</div></article></div>'''


def notices(content=""):
    return f'<section aria-label="Notifications alt+T" tabindex="-1" aria-live="polite"><ol id="notices">{content}</ol></section>'


def notice(text, path):
    return f'<li>{text} <a href="{path}">View</a></li>'


def _fields(draft=""):
    return f'''<div data-compose-post-id="post-0"><textarea aria-autocomplete="list" aria-label="What's happening?"
      placeholder="What's happening?" rows="1">{html.escape(draft)}</textarea></div>'''


INLINE_COMPOSER = '<div data-composer="v2" id="inline">' + _fields() + '''
  <input multiple tabindex="-1" type="file"><button data-slot="xds-button" type="button" aria-disabled="true"><span>Post</span></button></div>'''


def compose_window(*, draft="", preview="", hidden=False, upload=True, sent="Your post was sent",
                   sent_path="/fixtureowner/status/124", on_input="", on_send="", identity="window", submit="Post"):
    """The post window and its behaviour: Post works only once aria-disabled is gone."""
    attached = '<input multiple tabindex="-1" type="file">' if upload else ""
    return f'''<div role="dialog" id="{identity}" tabindex="-1" data-slot="xds-modal-surface" data-composer="v2"{" hidden" if hidden else ""}>
      <h2>Create post</h2><button data-slot="xds-button" aria-label="Close" type="button">x</button>
      <button data-slot="xds-button" type="button"><span>Drafts</span></button>{preview}{_fields(draft)}
      {attached}<button data-slot="xds-menu-trigger" aria-label="Who can reply: Everyone" type="button">o</button>
      <button data-slot="xds-button" type="button" aria-disabled="true" data-submit><span>{submit}</span></button></div>
      <script>(() => {{
        const root=document.documentElement, dialog=document.querySelector('#{identity}');
        const field=dialog.querySelector('textarea'), button=dialog.querySelector('[data-submit]');
        field.addEventListener('input', () => {{
          setTimeout(() => button.setAttribute('aria-disabled', String(!field.value.trim())), 30);
          {on_input}
        }});
        dialog.querySelector('input[type=file]')?.addEventListener('change', event => {{
          root.dataset.uploadCount=String(event.target.files.length);
          for (const file of event.target.files) {{
            const shown=document.createElement('img'); shown.alt='Attachment'; dialog.append(shown);
          }}
        }});
        button.addEventListener('click', () => {{
          if (button.getAttribute('aria-disabled') === 'true') return;
          root.dataset.sendClicks=String(Number(root.dataset.sendClicks || 0) + 1);
          root.dataset.submittedText=field.value;
          {on_send}
          dialog.remove();
          const sent={json.dumps(sent)};
          if (sent) document.querySelector('#notices').insertAdjacentHTML('beforeend',
            `<li>${{sent}} <a href="{sent_path}">View</a></li>`);
        }});
      }})();</script>'''
