# gen_conv_api.py — what ChatGPT's backend API says, read through the logged-in page: which
# conversation is generating, and which images it made after a send. Moved out of gen_images.py
# (roadmap D3, order T16), which imports every name here back, so `from gen_images import
# api_new_image_url` and the rest keep working.

from __future__ import annotations
from typing import TYPE_CHECKING
from error_line import first_line
if TYPE_CHECKING:  # types only: nothing here runs, so importing this module needs no Playwright
    from typing import TypedDict, TypeGuard
    from playwright.sync_api import Page
    ConvImage = TypedDict("ConvImage", {"id": str, "size": int, "w": int | None, "h": int | None, "t": float})
    ConvImages = TypedDict("ConvImages", {"images": list[ConvImage]})  # what _CONV_IMAGES_JS answers, or {"error": str}
    Download = TypedDict("Download", {"url": str, "name": str | None})  # what _FILE_URL_JS answers, or {"error": str}

_NEWEST_CONV_JS = r"""
async () => {
  const s = await fetch('/api/auth/session', { credentials: 'include' })
    .then(x => (x.ok ? x.json() : null)).catch(() => null);
  const tok = s && s.accessToken;
  if (!tok) return { error: 'no access token' };
  const H = { Authorization: 'Bearer ' + tok, 'Content-Type': 'application/json' };
  const l = await fetch('/backend-api/conversations?offset=0&limit=1&order=updated',
    { credentials: 'include', headers: H });
  if (!l.ok) return { error: 'conversations list HTTP ' + l.status };
  const j = await l.json();
  if (!j.items || !j.items.length) return { error: 'conversations list empty' };
  const it = j.items[0];
  const ageMin = (Date.now() - new Date(it.create_time).getTime()) / 60000;
  if (!(ageMin >= -5 && ageMin <= 10)) return { error: 'newest conversation is ' + Math.round(ageMin) + 'm old, not this run' };
  return { id: it.id };
}
"""


_CONV_IMAGES_JS = r"""
async (convId) => {
  const s = await fetch('/api/auth/session', { credentials: 'include' }).then(x => x.ok ? x.json() : null).catch(() => null);
  const tok = s && s.accessToken; if (!tok) return { error: 'no token' };
  const H = { Authorization: 'Bearer ' + tok, 'Content-Type': 'application/json' };
  const g = await fetch('/backend-api/conversation/' + convId, { credentials: 'include', headers: H });
  if (!g.ok) return { error: 'conversation HTTP ' + g.status };
  const c = await g.json();
  const msgs = Object.values(c.mapping || {}).map(n => n.message).filter(Boolean).sort((a, b) => (a.create_time || 0) - (b.create_time || 0));
  const out = [];
  for (const m of msgs) {
    const role = m.author && m.author.role;
    if (role !== 'tool' && role !== 'assistant') continue;
    for (const part of ((m.content && m.content.parts) || [])) {
      if (part && typeof part === 'object' && part.content_type === 'image_asset_pointer' && part.asset_pointer) {
        const id = part.asset_pointer.split('://')[1] || part.asset_pointer;
        out.push({ id, size: part.size_bytes || 0, w: part.width, h: part.height, t: m.create_time || 0 });
      }
    }
  }
  return { images: out };
}
"""

_FILE_URL_JS = r"""
async (fileId) => {
  const s = await fetch('/api/auth/session', { credentials: 'include' }).then(x => x.ok ? x.json() : null).catch(() => null);
  const tok = s && s.accessToken; if (!tok) return { error: 'no token' };
  const H = { Authorization: 'Bearer ' + tok, 'Content-Type': 'application/json' };
  const d = await fetch('/backend-api/files/' + fileId + '/download', { credentials: 'include', headers: H });
  if (!d.ok) return { error: 'download HTTP ' + d.status };
  const j = await d.json();
  return { url: j.download_url || j.url || null, name: j.file_name || null };
}
"""
# Public, so gen_images can import them back under the private names they had there.
NEWEST_CONV_JS, CONV_IMAGES_JS, FILE_URL_JS = _NEWEST_CONV_JS, _CONV_IMAGES_JS, _FILE_URL_JS


def is_real_conv(url: str | None) -> TypeGuard[str]:
    """A /c/<id> URL of a SERVER conversation. A fresh chat first shows a client-side
    placeholder /c/local-chatgpt:<uuid> (seen 2026-10-05, batch grapes): it contains "/c/"
    but the backend API 400s on it and a reload of it lands on the home page, so the
    capture loop spun on it. Treat it as unresolved."""
    return bool(url) and "/c/" in url and "/c/local-" not in url


def conv_id_of(conv_url: str | None) -> str | None:
    if conv_url and "/c/" in conv_url:
        return conv_url.split("/c/")[1].split("?")[0].strip("/")
    return None


def api_new_image_url(page: Page, conv_url: str | None, after_ts: float) -> str | None:
    """The signed download URL of the newest image the conversation holds that was created
    AFTER `after_ts` (the send), read through the backend API. None if not there yet."""
    conv_id = conv_id_of(conv_url)
    if not conv_id:
        return None
    r = _conv_images_answer(page, conv_id)
    if r is None:
        return None
    im = _newest_since(r.get("images", []), after_ts)
    if im is None:
        return None
    u = _download_answer(page, im)
    if u is None:
        return None
    print(f"   api-capture: render {im['id']} ({im.get('w')}x{im.get('h')}, {im.get('size')} bytes) "
          "found via the backend API")
    return u["url"]


def _error_of(answer: object) -> object:
    """The error in an answer of our JavaScript, None when it has none or is empty. Anything else that is no object
    raises what its .get would give: the JavaScript always answers an object, so it never happens live."""
    if not answer:
        return None
    if not isinstance(answer, dict):
        raise AttributeError(f"{type(answer).__name__!r} object has no attribute 'get'")
    return answer.get("error")


def _lists_images(answer: object) -> TypeGuard[ConvImages]:
    """An answer of _CONV_IMAGES_JS that is no error: that script fixes its shape."""
    return isinstance(answer, dict) and not answer.get("error")


def _gives_a_url(answer: object) -> TypeGuard[Download]:
    """An answer of _FILE_URL_JS that holds a URL: that script fixes its shape."""
    return isinstance(answer, dict) and bool(answer.get("url"))


def _conv_images_answer(page: Page, conv_id: str) -> ConvImages | None:
    """The backend API's answer listing the conversation's images; None, with a line saying why,
    when the read raises or the answer is an error. Its "images" is the caller's to read: a
    value there that isn't a list raises as it always did, where it is iterated."""
    try:
        r: object = page.evaluate(_CONV_IMAGES_JS, conv_id)
    except Exception as e:
        print(f"   api-capture: conversation read failed ({first_line(e)[:80]})")
        return None
    if not _lists_images(r):
        print(f"   api-capture: {_error_of(r)}")
        return None
    return r


def _newest_since(images: list[ConvImage], after_ts: float) -> ConvImage | None:
    """The newest image created after `after_ts` (5 s of slack); the last listed of a tie. None if none."""
    fresh: list[ConvImage] = [im for im in images if (im.get("t") or 0) >= after_ts - 5]
    if not fresh:
        return None
    return sorted(fresh, key=lambda x: x.get("t") or 0)[-1]


def _download_answer(page: Page, image: ConvImage) -> Download | None:
    """The backend API's answer for one image record's download URL, when it holds a URL; None,
    with a line saying why, when it doesn't. The record's "id" is read inside the try, as the
    read's argument: a record without one is a failed read ("download-url failed ('id')")."""
    try:
        u: object = page.evaluate(_FILE_URL_JS, image["id"])
    except Exception as e:
        print(f"   api-capture: download-url failed ({first_line(e)[:80]})")
        return None
    if not _gives_a_url(u):
        print(f"   api-capture: no download url ({_error_of(u)})")
        return None
    return u


def api_fresh_ids(page: Page, conv_url: str | None, after_ts: float) -> set[str] | None:
    """file_ids of the images THIS conversation created after `after_ts`, per the
    backend API; None if it cannot be read. The reload path accepts only these: a
    reloaded page surfaces images the baseline never saw (older renders of a long pool
    chat, other chats' images), and a hung send that never generated anything used to
    capture one of those strays as the result (golden-kitty-dominance, 2026-09-25: a
    carousel slide captured another chat's tweet image, then an old carousel's slide)."""
    conv_id = conv_id_of(conv_url)
    if not conv_id:
        return None
    try:
        r = page.evaluate(_CONV_IMAGES_JS, conv_id)
    except Exception:
        return None
    if not isinstance(r, dict) or r.get("error"):
        return None
    return {im["id"] for im in r.get("images", []) if (im.get("t") or 0) >= after_ts - 5}


def resolve_conv_url(page: Page, conv_url: str | None) -> str | None:
    """The /c/<id> URL of the conversation that is generating. A reload that lands
    anywhere else abandons the render, so never guess: current URL, else the backend
    API's newest just-created conversation, else None (caller must NOT navigate)."""
    if is_real_conv(conv_url):
        return conv_url
    if is_real_conv(page.url):
        return page.url
    try:
        r = page.evaluate(_NEWEST_CONV_JS)
    except Exception as e:
        r = {"error": first_line(e)}
    if isinstance(r, dict) and r.get("id"):
        url = "https://chatgpt.com/c/" + r["id"]
        print(f"   conversation id resolved via backend API: {url}")
        return url
    print(f"   could not resolve the conversation URL ({(r or {}).get('error')}); staying on the page instead of reloading")
    return None
