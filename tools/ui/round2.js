/* round2.js: the round 2 pages used by hand, on the real App Server (run after seed.js, through tools/live/drive.mjs):
   a pasted vacation sheet checked, imported and taken back; a request from a chat link; a payroll layout; a first week page.
   Resolves to {ok, log}. */
(async function () {
  const log = [], sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  let bad = 0;
  const say = (ok, t) => { log.push((ok ? 'ok   ' : 'FAIL ') + t); if (!ok) bad++; };
  const $ = (s) => document.querySelector(s), $$ = (s) => [...document.querySelectorAll(s)];
  async function until(fn, what, ms) {
    const end = Date.now() + (ms || 40000);
    while (Date.now() < end) { try { const v = fn(); if (v) return v; } catch (e) {} await sleep(150); }
    throw new Error('timed out waiting for: ' + what);
  }
  async function go(hash, ready) {
    if (location.hash !== hash) window.UI_READY = false;
    location.hash = hash;
    await until(() => window.UI_READY && ready(), hash); await sleep(400);
  }
  const btn = (re) => $$('button').find((b) => b.offsetParent && re.test(b.textContent.trim()));
  function type(i, v) { i.focus(); i.value = v; i.dispatchEvent(new Event('input', { bubbles: true })); i.dispatchEvent(new Event('change', { bubbles: true })); }
  async function part(name, fn) { try { await fn(); } catch (e) { say(false, name + ': ' + (e && e.message || e)); } }
  await part('import', async () => {
    await go('#leaveimport', () => $('.r2-page textarea'));
    type($('.r2-page textarea'), 'Name\tDays a year\tTaken\tNote\nAisha Bello\t20\t2,5\tprivate\nNobody Here\t20\t1\t');
    btn(/^Check it$/).click();
    const b = await until(() => btn(/^Import 1 row$/), 'one row ready');
    say(/Left out: Note/.test($('.r2-page').textContent), 'import: the note column is left out');
    say(/Nobody Here/.test($('.r2-page').textContent), 'import: the unknown name is asked about');
    b.click(); await until(() => btn(/^Take it back$/), 'the import in the list'); say(true, 'import: one row in');
    btn(/^Take it back$/).click(); await until(() => $('.anvil-modal-content button'), 'the question'); await sleep(500);
    $$('.anvil-modal-content button').filter((x) => x.offsetParent && /^Take it back$/.test(x.textContent.trim())).pop().click();
    await until(() => $$('.r2-row').some((x) => /Taken back/.test(x.textContent)), 'taken back');
    say(true, 'import: taken back');
  });
  await part('ask', async () => {
    const y = new Date().getFullYear() + 1;
    await go('#ask/vacation+15+to+17+mar+' + y, () => $('.to-req'));
    await sleep(1200);
    const vals = $$('.to-req input').map((i) => i.value).join(' ');
    say(vals.includes(y + '-03-15') && vals.includes(y + '-03-17'), 'ask: the link fills in the form: ' + vals);
    btn(/^Send request$/).click();
    await until(() => /Tell your manager/.test($('.r2-page').innerText), 'the message');
    const m = $('.r2-sent .anvil-role-r2-copybox').textContent;
    say(/#approve\//.test(m) && !/vacation/i.test(m), 'ask: the message has the approve link and no type: ' + m.trim());
  });
  await part('payroll', async () => {
    await go('#payroll', () => $('.r2-col'));
    say(/Matches/.test($('.r2-totals').textContent), 'payroll: the days off add up twice');
    type($$('.r2-ask input[type=text]').filter((i) => i.offsetParent).pop(), 'Test layout'); btn(/^Save the layout$/).click(); await sleep(3000);
    say($$('.r2-topbar select option').some((o) => /Test layout/.test(o.textContent)), 'payroll: the layout is saved');
  });
  await part('first week', async () => {
    await go(window.SEED.welcome, () => $('.r2-welcome'));
    const t = $('.r2-welcome').innerText;
    say(/Welcome to/.test(t) && !/Reyes|@/.test(t), 'first week: opens by its private address, without surname or email');
    await go(window.SEED.away, () => $('.aw'));
    say(!/Vacation|Parental|Sick|Personal|Dubois/.test($('.aw').innerText), 'away screen: no type of leave, no surname');
    await go('#home', () => $('.hr-hello'));
  });
  return JSON.stringify({ ok: !bad, log }, null, 1);
})();
