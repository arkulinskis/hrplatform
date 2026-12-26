/* race.js: several people saving at the same moment, on the real App Server (run after seed.js, through tools/live/drive.mjs).
   Three copies of the app in one page press the same kind of button in the same instant. Resolves to {ok, log}. */
(async function () {
  const log = [], sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  let bad = 0;
  const say = (ok, t) => { log.push((ok ? 'ok   ' : 'FAIL ') + t); if (!ok) bad++; };
  async function until(fn, what, ms) {
    const end = Date.now() + (ms || 60000);
    while (Date.now() < end) { try { const v = fn(); if (v) return v; } catch (e) {} await sleep(150); }
    throw new Error('timed out waiting for: ' + what);
  }
  const box = document.createElement('div'); box.style.cssText = 'position:fixed;inset:0;z-index:9999;background:#fff;overflow:auto'; document.body.appendChild(box);
  async function open(n, hash, ready) {
    box.textContent = '';
    const fs = [];
    for (let i = 0; i < n; i++) { const f = document.createElement('iframe'); f.style.cssText = 'width:1200px;height:800px;border:0'; f.src = location.origin + '/' + hash; box.appendChild(f); fs.push(f); }
    for (const f of fs) await until(() => f.contentWindow.UI_READY && f.contentWindow.location.hash === hash && ready(f.contentDocument), hash);
    await sleep(600);
    return fs.map((f) => f.contentDocument);
  }
  const btn = (d, re) => [...d.querySelectorAll('button')].find((b) => b.offsetParent && re.test(b.textContent.trim()));
  function type(d, input, v) {
    const W = d.defaultView; input.focus(); input.value = v;
    input.dispatchEvent(new W.Event('input', { bubbles: true })); input.dispatchEvent(new W.Event('change', { bubbles: true }));
  }
  try {
    // 1. three HR admins add a different team to the same list
    let ds = await open(3, '#settings/company', (d) => d.querySelector('.st-list-departments input'));
    ds.forEach((d, i) => type(d, d.querySelector('.st-list-departments input'), 'Race team ' + i));
    ds.forEach((d) => btn({ querySelectorAll: (s) => d.querySelector('.st-list-departments').querySelectorAll(s) }, /^Add$/).click());
    await sleep(6000);
    let [d] = await open(1, '#settings/company', (x) => x.querySelector('.st-list-departments input'));
    const n = [0, 1, 2].filter((i) => d.querySelector('.st-list-departments').textContent.includes('Race team ' + i)).length;
    say(n === 3, 'three teams added at once: ' + n + ' kept');
    // 2. one request answered three times in the same instant
    ds = await open(3, '#timeoff/approvals', (x) => btn(x, /^Approve$/));
    const before = [...ds[0].querySelectorAll('.to-row')].filter((r) => r.offsetParent).length;
    ds.forEach((x) => btn(x, /^Approve$/).click());
    await sleep(2500);
    const told = ds.map((x) => [...x.querySelectorAll('.anvil-notification, .alert')].map((a) => a.textContent.trim()).join(' / '));
    await sleep(3500);
    [d] = await open(1, '#timeoff/approvals', (x) => x.querySelector('.to-appr-box'));
    const after = [...d.querySelectorAll('.to-row')].filter((r) => r.offsetParent).length;
    say(after === before - 1, 'one request approved three times at once: ' + before + ' waiting before, ' + after + ' after; said: ' + JSON.stringify(told));
    // 3. one document signed three times in the same instant
    const doc = window.SEED.sign;
    ds = await open(3, doc, (x) => btn(x, /^Open the document$/));
    btn(ds[0], /^Open the document$/).click(); await sleep(2500);
    ds = await open(3, doc, (x) => btn(x, /^Sign$/) && !btn(x, /^Sign$/).disabled);
    for (const x of ds) { type(x, x.querySelector('.r2-narrow .r2-form input[type=text]'), 'Sam Rivera'); x.querySelector('.r2-narrow input[type=checkbox]').click(); }
    await sleep(400);
    ds.forEach((x) => btn(x, /^Sign$/).click());
    await sleep(6000);
    [d] = await open(1, doc, (x) => /Signed by Sam Rivera/.test(x.body.textContent));
    say(true, 'signed once: ' + d.body.textContent.match(/Signed by Sam Rivera on [^.]+/)[0]);
    [d] = await open(1, window.SEED.me + '/history', (x) => x.querySelector('.hr-hist'));
    const lines = [...d.querySelectorAll('.hr-hist')].filter((x) => /Signed document/.test(x.textContent)).length;
    say(lines === 1, 'the signature is in the history ' + lines + ' time(s)');
    // 4. all of that was one sign-in
    [d] = await open(1, '#access/log', (x) => x.querySelector('.r2-row'));
    const sins = [...d.querySelectorAll('.r2-row')].filter((x) => /Sign-in/.test(x.textContent)).length;
    say(sins >= 1 && sins <= 2, sins + ' sign-in line(s) in the access log for one browser');
  } catch (e) { say(false, String(e && e.message || e)); }
  box.remove();
  return JSON.stringify({ ok: !bad, log }, null, 1);
})();
