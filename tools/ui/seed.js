/* hrseed.js: defines window.hrSeed() (it does not run anything by itself). tools/ui_test.py evaluates this before
   every script, so phone.js, a11y.js, design.js and the screenshots share one way to get a signed-in HR admin of a
   company with sample data, plus ids for the pages that need one.
   window.hrSeed(name) -> {person, job, checklist, review, policy, cycle, member: [every member page address]} */
window.hrSeed = async function (name) {
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  async function until(fn, what, ms) {
    const end = Date.now() + (ms || 30000);
    while (Date.now() < end) { try { const v = fn(); if (v) return v; } catch (e) {} await sleep(150); }
    throw new Error('timed out waiting for: ' + what);
  }
  const $ = (s) => document.querySelector(s), $$ = (s) => Array.from(document.querySelectorAll(s));
  function type(input, value) {
    input.focus(); input.value = value;
    input.dispatchEvent(new Event('input', { bubbles: true })); input.dispatchEvent(new Event('change', { bubbles: true }));
  }
  async function go(hash, ready) {
    if (location.hash !== hash) window.UI_READY = false;
    location.hash = hash;
    await until(() => window.UI_READY && location.hash === hash && (!ready || ready()), hash, 40000);
    await sleep(250);
  }
  const first = (sel) => { const a = $(sel); return a ? a.getAttribute('href') : null; };
  if (location.hash !== '#auth/signup') window.UI_READY = false;
  location.hash = '#auth/signup';
  await until(() => window.UI_READY && $$('.au-card input').length >= 3, 'sign-up');
  const inputs = $$('.au-card input[type=text], .au-card input[type=email], .au-card input[type=password]');
  type(inputs[0], name || 'Sam Rivera'); type(inputs[1], 'seed' + Date.now() + Math.floor(Math.random() * 1000) + '@example.com');
  type(inputs[2], 'Hb-' + Math.random().toString(36).slice(2) + '-Kq7');
  const tick = $('.au-card input[type=checkbox]'); if (tick && !tick.checked) tick.click();
  $$('.anvil-role-btn-block button').find((b) => /Create account/.test(b.textContent)).click();
  await until(() => window.UI_READY && $('.hr-setup'), 'company setup page', 60000);
  type($('.hr-setup input'), 'Northwind Bakery Co-op');
  $$('.hr-setup button').find((b) => /Create my workspace/.test(b.textContent)).click();
  await until(() => location.hash === '#home' && window.UI_READY && $('.hr-hello'), 'home with sample data', 90000);
  const S = { me: first('.ui-menu a[href^="#person/"]') };
  await go('#people', () => $$('.hr-pcard').length > 5);
  S.person = $$('.hr-pcard').map((a) => a.getAttribute('href')).find((h) => h && !/#person\/?$/.test(h));
  try { await go('#hiring', () => $('a[href^="#job/"]')); S.job = first('a[href^="#job/"]'); } catch (e) {}
  try { await go('#onboarding', () => $('a[href^="#checklist/"]')); S.checklist = first('a[href^="#checklist/"]'); } catch (e) {}
  try { await go('#performance', () => $('a[href^="#review/"]')); S.review = first('a[href^="#review/"]'); S.cycle = first('a[href^="#cycle/"]'); } catch (e) {}
  try { await go('#docs', () => $('a[href^="#policy/"]')); S.policy = first('a[href^="#policy/"]'); } catch (e) {}
  try { await go('#plans', () => $('a[href^="#plan/"]')); S.plan = first('a[href^="#plan/"]'); } catch (e) {}
  // round 2: a document to sign, a first week page with its private address, the wall screen
  const press = (t) => $$('button').find((b) => b.offsetParent && b.textContent.trim() === t).click();
  try { await go('#sign', () => $('a[href^="#sign/"]')); S.sign = first('a[href^="#sign/"]'); } catch (e) {}
  try { await go('#people'); const jo = $$('.hr-pcard').find((a) => /Jonah/.test(a.textContent)).getAttribute('href').split('/')[1]; S.firstweek = '#firstweek/' + jo;
    await go(S.firstweek, () => $('.r2-preview .r2-week')); press('Save and refresh the preview'); await sleep(1500);
    press('Make the link'); await until(() => /#welcome/.test($('.r2-linkbox').textContent), 'first week link');
    S.welcome = $('.r2-linkbox').textContent.match(/#welcome\/[\w-]+/)[0]; } catch (e) { S.oops = String(e); }
  try { await go('#timeoff/calendar', () => $('#to-board-h')); press("Make the screen's address");
    await until(() => $$('.to-feed-on input').some((i) => /#away/.test(i.value)), 'wall screen address');
    S.away = $$('.to-feed-on input').map((i) => i.value).find((v) => /#away/.test(v)).replace(/^[^#]*/, ''); } catch (e) { S.oops = String(e); }
  S.member = ['#home', '#people', S.person, '#org', '#plans', S.plan, '#timeoff', '#timeoff/calendar', '#timeoff/approvals', '#hiring',
    S.job, '#onboarding', S.checklist, '#performance', '#performance/goals', '#performance/kudos', '#performance/pulse',
    S.review, S.cycle, '#docs', S.policy, '#reports', '#settings', '#settings/fields', '#settings/timeoff', '#more', '#profile',
    '#access', '#access/log', '#access/review', '#leaveimport', '#rules', '#ask', '#sign', S.sign, '#dates', '#payroll', S.firstweek, S.welcome, S.away, '#suggest'].filter(Boolean);
  window.SEED = S;
  await go('#home', () => $('.hr-hello'));
  return S;
};
window.hrSeed().catch((e) => ({ error: String(e && e.message || e) }));
