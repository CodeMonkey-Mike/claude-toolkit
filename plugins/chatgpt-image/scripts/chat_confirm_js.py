# chat_confirm_js.py — the JavaScript that registers a chat at its birth, run in the chat's own page by
# chat_pool.confirm_and_register. Moved out of chat_pool.py unchanged (roadmap D6, order T19), which imports it
# back under its old private name.

# The in-page registration routine stays LITERAL JS (page.evaluate body) — it is the
# battle-tested code from chat-pool.js confirmAndRegister, moved verbatim so the
# hardening travels with it: API-confirmed conversation id (page.url() lied for ~2
# weeks, found 2026-07-22), the ±age adoption safety (never rename a human's chat),
# the auto-title race wait (2026-07-30), and the read-back-verified rename.
CONFIRM_JS = r"""
async (wantTitle) => {
  const s = await fetch('/api/auth/session', { credentials: 'include' })
    .then(x => (x.ok ? x.json() : null)).catch(() => null);
  const tok = s && s.accessToken;
  if (!tok) return { error: 'no access token' };
  const H = { Authorization: 'Bearer ' + tok, 'Content-Type': 'application/json' };

  const urlId = (location.pathname.match(/\/c\/([a-z0-9-]+)/i) || [])[1] || null;
  let id = null;
  if (urlId) {
    const g = await fetch('/backend-api/conversation/' + urlId, { credentials: 'include', headers: H });
    if (g.ok) id = urlId;
  }
  if (!id) {
    const l = await fetch('/backend-api/conversations?offset=0&limit=1&order=updated',
      { credentials: 'include', headers: H });
    if (!l.ok) return { error: 'conversations list HTTP ' + l.status, urlId };
    const j = await l.json();
    if (!j.items || !j.items.length) return { error: 'conversations list empty', urlId };
    // SAFETY: only adopt the newest conversation if it was CREATED moments ago (this
    // run's fresh chat). An older chat that merely got updated could be Mike chatting
    // in parallel — renaming that would hijack a human's chat. Fail registration instead.
    const it = j.items[0];
    const ageMin = (Date.now() - new Date(it.create_time).getTime()) / 60000;
    if (!(ageMin >= -5 && ageMin <= 10)) {
      return { error: `newest conversation created ${Math.round(ageMin)}m ago — not this run's fresh chat, refusing to adopt/rename it`, urlId };
    }
    id = it.id;
  }

  // Wait out ChatGPT's ASYNC auto-title before renaming (2026-07-30 race): once it has
  // landed, our rename is the last write and sticks. Bounded; healTitles backstops.
  for (let i = 0; i < 9; i++) {
    const g = await fetch('/backend-api/conversation/' + id, { credentials: 'include', headers: H })
      .then(x => (x.ok ? x.json() : null)).catch(() => null);
    const t = g && g.title;
    if (t && !/^new chat$/i.test(t)) break;
    await new Promise(res => setTimeout(res, 5000));
  }

  // Rename to the gated title, then VERIFY it stuck — with retries. The single
  // immediate read-back shipped five false "rename did not stick" reports on
  // 2026-08-11 whose renames HAD landed (read-after-write lag), orphaning the
  // fresh chat. Retries tolerate the lag; a late auto-title overwrite gets
  // re-PATCHed (our write is then the last one and wins). Worst case ~21s.
  let got = null, verified = false, lastPatch = null;
  for (let a = 0; a < 7; a++) {
    if (a > 0) await new Promise(res => setTimeout(res, a * 1000));
    if (got === null || got !== wantTitle) {
      const p = await fetch('/backend-api/conversation/' + id, {
        method: 'PATCH', credentials: 'include', headers: H, body: JSON.stringify({ title: wantTitle }),
      }).catch(() => null);
      lastPatch = p ? p.status : 'network';
    }
    const back = await fetch('/backend-api/conversation/' + id, { credentials: 'include', headers: H })
      .then(x => (x.ok ? x.json() : null)).catch(() => null);
    got = back ? (back.title || '') : null;
    if (got === wantTitle) { verified = true; break; }
  }
  return { id, urlId, verified, got, lastPatch, mismatched: !!(urlId && urlId !== id) };
}
"""
