/* hr-nd.js: the company model. The org chart as a small stepped building: every team is a block, managers' blocks
   stand higher, each person is a figure with a name plate. Drawn with ND.stage (nd-stage.js), only while something
   moves, so an open page costs nothing.

   HR.model(el, {onSelect(id), onMove(id, bossId)}) -> { data(json), focus(id), select(id), turn(step), dispose() }
     data(json)   org_chart() reply {nodes, open_roles}; people already on stage walk to their new place
     onMove       with it, a figure can be dragged (mouse or pen) onto someone else to report to them
     focus(id)    show that person and everyone below them ('' = the whole company)
   Every action has a button beside the canvas (Components/OrgModel, Pages/Org): a canvas has no keyboard. */
(function () {
  var HR = window.HR = window.HR || {};
  var BODY = ['#6750A4', '#B4527A', '#3B70B8', '#C2654A', '#3C8C5C', '#75707F'];
  var CW = 1.74, CD = 2.02, GAP = 0.5, STEP = 0.72, LGAP = 0.95;

  function clip(s, n) { s = String(s || ''); return s.length > n ? s.slice(0, n - 1).trim() + '…' : s; }
  function ease(t) { return 1 - Math.pow(1 - t, 3); }

  /* ---- who stands where */
  function plan(data, focusId, cap, small) {
    var by = {}, roots = [];
    data.nodes.forEach(function (n) { by[n.id] = { n: n, kids: [], id: n.id }; });
    data.nodes.forEach(function (n) {
      var me = by[n.id], m = n.manager_id && by[n.manager_id];
      if (m && m !== me) m.kids.push(me); else roots.push(me);
    });
    (data.open_roles || []).forEach(function (r, i) {
      var o = { id: 'open-' + i, open: true, kids: [], n: { id: 'open-' + i, name: 'Open role', title: r.title, department: r.department } };
      if (r.manager_id && by[r.manager_id]) by[r.manager_id].kids.push(o);
    });
    function below(x) { return x.kids.reduce(function (s, k) { return s + (k.open ? 0 : 1) + below(k); }, 0); }
    function order(a, b) { return (b.kids.length ? 1 : 0) - (a.kids.length ? 1 : 0) || (a.open ? 1 : 0) - (b.open ? 1 : 0) || String(a.n.name).localeCompare(b.n.name); }
    var top = focusId && by[focusId] ? [by[focusId]] : roots.sort(order), shown = 0, blocks = [], queue = [];
    if (!top.length) return { blocks: [], people: [], levels: 0 };
    function block(people, level, boss) {
      var n = people.length, cols = n <= 3 ? n : n <= 8 ? Math.ceil(n / 2) : n <= 15 ? 4 : Math.ceil(Math.sqrt(n) * 1.25);
      cols = Math.min(n, Math.max(cols, Math.min(6, people.filter(function (p) { return p.kids.length; }).length)));   // managers share the front row
      var b = { people: people, level: level, boss: boss, cols: cols, rows: Math.ceil(n / cols), kids: [], name: '' };
      var count = {};
      people.forEach(function (p) { p.block = b; var d = p.n.department || ''; count[d] = (count[d] || 0) + 1; });
      b.name = Object.keys(count).sort(function (x, y) { return count[y] - count[x]; })[0] || '';
      b.mixed = n > 1 && count[b.name] / n < 0.6;   // heads of different teams: named after who they report to
      if (b.mixed) b.name = boss ? String(boss.n.name).split(' ')[0] + "'s team" : 'Top of the company';
      b.w = cols * CW + 0.5; b.d = b.rows * CD + 0.35;
      shown += n; blocks.push(b); queue.push(b);
      return b;
    }
    var first = block(top.slice(0, 24), 0, null), flat = small && data.nodes.length > 18;   // a big company on a phone: two steps at a time, "+11" on a manager's plate says how many stand below
    while (queue.length) {
      var q = queue.shift();
      q.people.forEach(function (p) {
        p.more = 0;
        if (!p.kids.length) return;
        if ((shown + p.kids.length > cap || flat) && q.level > 0) { p.more = below(p); return; }
        var kids = p.kids.slice().sort(order), extra = kids.length > 24 ? kids.length - 24 : 0;
        if (extra) p.more = extra;
        q.kids.push(block(kids.slice(0, 24), q.level + 1, p));
      });
    }
    (function width(b) {
      var s = b.kids.reduce(function (t, k) { width(k); return t + k.span; }, 0) + GAP * Math.max(0, b.kids.length - 1);
      b.span = Math.max(b.w, s); b.sum = s;
    })(first);
    var levels = blocks.reduce(function (m, b) { return Math.max(m, b.level); }, 0) + 1, zs = [], z = 0;
    for (var l = 0; l < levels; l++) {
      var deep = Math.max.apply(null, blocks.filter(function (b) { return b.level === l; }).map(function (b) { return b.d; }));
      zs.push(z); z += deep + LGAP;
    }
    (function put(b, x) {
      b.x = x; b.z = zs[b.level] + b.d / 2; b.h = 0.66 + (levels - 1 - b.level) * STEP;
      b.people.forEach(function (p, i) {
        var row = Math.floor(i / b.cols), inRow = Math.min(b.cols, b.people.length - row * b.cols);
        p.x = x + (i % b.cols - (inRow - 1) / 2) * CW; p.z = b.z + b.d / 2 - 0.98 - row * CD; p.y = b.h;   // row 0 = the front
      });
      var left = x - b.sum / 2;
      b.kids.forEach(function (k) { put(k, left + k.span / 2); left += k.span + GAP; });
    })(first, 0);
    var people = [];
    blocks.forEach(function (b) { people = people.concat(b.people); });
    return { blocks: blocks, people: people, levels: levels };
  }

  HR.model = function (el, opts) {
    opts = opts || {};
    var S = { data: null, focus: '', sel: '', yaw: opts.yaw === undefined ? -0.38 : opts.yaw, yawTo: null, dead: false }, X = null, raf = 0, stage, dragged = false;
    if (el.clientWidth < 600) S.yaw *= 0.5;
    S.yawTo = S.yaw;
    var calm = matchMedia('(prefers-reduced-motion: reduce)').matches;

    function build(ctx) {
      var T = ctx.THREE, scene = ctx.scene, R = ctx.renderer;
      R.shadowMap.enabled = true; R.shadowMap.type = T.PCFSoftShadowMap;
      var dark = lum(ctx.color('--c-bg', '#fff')) < 0.2;
      var sky = new T.HemisphereLight(0xffffff, 0xcfc4dd, 1.55); scene.add(sky);
      var key = new T.DirectionalLight(0xfff3e2, 2.2); key.castShadow = true;
      key.shadow.mapSize.set(ctx.small ? 1024 : 2048, ctx.small ? 1024 : 2048); key.shadow.bias = -0.0006; key.shadow.normalBias = 0.03; key.shadow.radius = 5;
      var rim = new T.DirectionalLight(0xbfd0ff, 0.7);
      scene.add(key, key.target, rim);
      var floor = new T.Mesh(new T.PlaneGeometry(1, 1), new T.ShadowMaterial({ opacity: 0.17 }));
      floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; scene.add(floor);
      var pts = [[0, 0], [0.33, 0], [0.36, 0.04], [0.35, 0.12], [0.27, 0.42], [0.235, 0.62], [0.21, 0.72], [0.13, 0.79], [0, 0.8]].map(function (p) { return new T.Vector2(p[0], p[1]); });
      var body = new T.LatheGeometry(new T.SplineCurve(pts).getPoints(26), ctx.small ? 20 : 30);
      var head = new T.SphereGeometry(0.225, ctx.small ? 18 : 28, ctx.small ? 14 : 20);
      X = { T: T, ctx: ctx, scene: scene, sky: sky, key: key, rim: rim, floor: floor, body: body, head: head, group: null, at: {}, dark: dark, max: R.capabilities.getMaxAnisotropy() };
      X.ring = new T.Mesh(new T.TorusGeometry(0.46, 0.045, 12, 48), new T.MeshStandardMaterial({ color: ctx.color('--c-brand', '#6750A4'), roughness: 0.4 }));
      X.ring.rotation.x = Math.PI / 2; X.ring.visible = false; scene.add(X.ring);
      el.addEventListener('pointerdown', down);
      tint(dark);
      if (S.data) draw();
      return {
        frame: function () { pose(); }, resize: function () { aim(); },
        pick: function (o, hit) { if (dragged) return; var p = o.userData.people && o.userData.people[hit.instanceId]; if (p && !p.open) { api.select(p.id); if (opts.onSelect) opts.onSelect(p.id); } },
        dispose: function () { el.removeEventListener('pointerdown', down); X = null; }
      };
    }
    function tint(dark) {   // the light for a light or a dark page
      X.dark = dark; X.sky.groundColor.set(dark ? 0x35313d : 0xcfc4dd); X.sky.intensity = dark ? 1.5 : 1.55;
      X.key.intensity = dark ? 1.9 : 2.2; X.floor.material.opacity = dark ? 0.45 : 0.17; X.ring.material.color.copy(X.ctx.color('--c-brand', '#6750A4'));
    }
    function retheme() {
      if (S.dead || !el.isConnected) return api.dispose();
      setTimeout(function () { if (!X || S.dead) return; tint(lum(X.ctx.color('--c-bg', '#fff')) < 0.2); if (S.data) draw(); }, 60);
    }
    var watch = new MutationObserver(retheme), wide = matchMedia('(prefers-color-scheme: dark)');
    watch.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] }); wide.addEventListener('change', retheme);
    function lum(c) { return 0.3 * c.r + 0.6 * c.g + 0.1 * c.b; }

    function plates(P) {   // every name plate and block label in one picture, so they cost one draw call
      var T = X.T, W = 384, H = 128, cells = P.people.map(function (p) { return { p: p }; }).concat(P.blocks.filter(function (b) { return b.name; }).map(function (b) { return { b: b }; }));
      var cols = 5, rows = Math.max(1, Math.ceil(cells.length / cols)), c = document.createElement('canvas'); c.width = cols * W; c.height = rows * H;
      var g = c.getContext('2d'), css = getComputedStyle(el), f = css.getPropertyValue('--font-body') || 'sans-serif', ink = css.getPropertyValue('--c-ink').trim() || '#222';
      var muted = css.getPropertyValue('--c-muted').trim() || '#555', surf = css.getPropertyValue('--c-surface').trim() || '#fff';
      var pos = [], uv = [], idx = [];
      cells.forEach(function (cell, i) {
        var x = i % cols * W, y = Math.floor(i / cols) * H, k = pos.length / 3, w, h, q;
        g.textAlign = 'center'; g.textBaseline = 'middle';
        function fitText(text, size, weight, max, yy) { do { g.font = weight + ' ' + size + 'px ' + f; size -= 2; } while (size > 18 && g.measureText(text).width > max); g.fillText(text, x + W / 2, yy); }
        if (cell.p) {
          var n = cell.p.n;
          var mv = n.moved, ink2 = mv ? css.getPropertyValue('--c-on-brand-soft').trim() || ink : ink;
          g.fillStyle = cell.p.open ? 'rgba(0,0,0,0)' : mv ? css.getPropertyValue('--c-brand-soft').trim() || surf : surf; g.beginPath(); g.roundRect(x + 4, y + 4, W - 8, H - 8, 22); g.fill();
          if (cell.p.open) { g.strokeStyle = ink; g.globalAlpha = .55; g.lineWidth = 3; g.setLineDash([12, 9]); g.stroke(); g.setLineDash([]); g.globalAlpha = 1; }
          g.fillStyle = ink2; if (X.ctx.small) { fitText(clip(cell.p.open ? 'Open' : String(n.name).split(' ')[0] + (cell.p.more ? ' +' + cell.p.more : ''), 12), 70, 700, W - 30, y + 66); }
          else fitText(clip(cell.p.open ? 'Open role' : n.name, 26), 41, 700, W - 34, y + 44);
          g.fillStyle = cell.p.open ? ink : mv ? ink2 : muted; if (!X.ctx.small) fitText(clip((n.title || n.department || '') + (cell.p.more ? '  +' + cell.p.more : ''), 30), 31, 500, W - 30, y + 90);
          w = 1.56; h = 0.52;
          // a sign leaning back at the figure's feet
          var z = cell.p.z + 0.72, yb = cell.p.y + 0.03, lean = 0.36;
          q = [[-w / 2, yb, z], [w / 2, yb, z], [w / 2, yb + h * Math.cos(lean), z - h * Math.sin(lean)], [-w / 2, yb + h * Math.cos(lean), z - h * Math.sin(lean)]].map(function (v) { return [v[0] + cell.p.x, v[1], v[2]]; });
          cell.p.plate = k;
        } else {
          var b = cell.b; h = 0.5; w = h * 3; g.textAlign = 'left'; g.fillStyle = ink; var s = 58; do { g.font = '700 ' + s + 'px ' + f; s -= 3; } while (s > 26 && g.measureText(b.name).width > W - 16);
          g.fillText(b.name, x + 8, y + H / 2);
          var zf = b.z + b.d / 2 + 0.012, yt = b.h - 0.03, xl = b.x - b.w / 2 + 0.16;
          q = [[xl, yt - h, zf], [xl + w, yt - h, zf], [xl + w, yt, zf], [xl, yt, zf]];
        }
        q.forEach(function (v) { pos.push(v[0], v[1], v[2]); });
        var u0 = x / c.width, u1 = (x + W) / c.width, v1 = 1 - y / c.height, v0 = 1 - (y + H) / c.height;
        uv.push(u0, v0, u1, v0, u1, v1, u0, v1); idx.push(k, k + 1, k + 2, k, k + 2, k + 3);
      });
      var geo = new T.BufferGeometry(); geo.setAttribute('position', new T.Float32BufferAttribute(pos, 3)); geo.setAttribute('uv', new T.Float32BufferAttribute(uv, 2)); geo.setIndex(idx);
      var tex = new T.CanvasTexture(c); tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = Math.min(8, X.max);
      return new T.Mesh(geo, new T.MeshBasicMaterial({ map: tex, transparent: true, side: T.DoubleSide, depthWrite: false, toneMapped: false }));
    }

    function slab(w, d, h) {
      var T = X.T, r = 0.22, s = new T.Shape(), a = w / 2 - r, b = d / 2 - r, v = 0.05;
      s.moveTo(-a, -d / 2); s.lineTo(a, -d / 2); s.absarc(a, -b, r, -Math.PI / 2, 0); s.lineTo(w / 2, b); s.absarc(a, b, r, 0, Math.PI / 2);
      s.lineTo(-a, d / 2); s.absarc(-a, b, r, Math.PI / 2, Math.PI); s.lineTo(-w / 2, -b); s.absarc(-a, -b, r, Math.PI, Math.PI * 1.5);
      var g = new T.ExtrudeGeometry(s, { depth: h - v, bevelEnabled: true, bevelThickness: v, bevelSize: v, bevelOffset: -v, bevelSegments: 3, curveSegments: 6 });
      g.rotateX(-Math.PI / 2); return g;
    }

    function free(o) { o.traverse(function (m) { if (m.geometry && m.geometry !== X.body && m.geometry !== X.head) m.geometry.dispose(); if (m.material) { if (m.material.map) m.material.map.dispose(); m.material.dispose(); } if (m.isInstancedMesh) m.dispose(); }); X.scene.remove(o); }

    function draw() {
      var T = X.T, ctx = X.ctx, P = plan(S.data, S.focus, ctx.small ? 40 : 90, ctx.small), was = X.at, G = new T.Group();
      if (X.group) free(X.group);
      X.group = G; X.plan = P; ctx.pickables.length = 0; X.at = {};
      if (!P.people.length) { X.ring.visible = false; return go(1); }
      var teams = S.teams = S.teams || []; P.blocks.forEach(function (b) { if (!b.mixed && teams.indexOf(b.name) < 0) teams.push(b.name); });
      P.blocks.forEach(function (b) {
        if (!b.name) b.name = '';
        var c = ctx.color('--tone-' + (b.name && !b.mixed ? (teams.indexOf(b.name)) % 6 : 5) + '-bg', '#EADDFF');
        if (X.dark) c.lerp(new T.Color('#3b3843'), 0.45);
        var m = new T.Mesh(slab(b.w, b.d, b.h), new T.MeshStandardMaterial({ color: c, roughness: 0.82 }));
        m.position.set(b.x, 0, b.z); m.castShadow = m.receiveShadow = true; G.add(m);
      });
      var line = new T.MeshStandardMaterial({ color: ctx.color('--m-outline', '#79747E'), roughness: 0.6 });
      P.blocks.forEach(function (b) {   // from the manager's feet, over the edge, to the back of their team's block
        if (!b.boss) return;
        var p = b.boss, pb = p.block, z0 = p.z + 0.74, edge = pb.z + pb.d / 2, back = b.z - b.d / 2 + 0.1, v = function (x, y, z) { return new T.Vector3(x, y, z); };
        var curve = new T.CatmullRomCurve3([v(p.x, p.y + 0.03, z0), v(p.x, p.y + 0.03, edge - 0.05), v(p.x + (b.x - p.x) * 0.25, p.y - 0.25, edge + 0.3), v(b.x - (b.x - p.x) * 0.12, b.h + 0.22, back - 0.35), v(b.x, b.h + 0.02, back)], false, 'catmullrom', 0.35);
        var t = new T.Mesh(new T.TubeGeometry(curve, 36, 0.034, 8), line); t.castShadow = true; G.add(t);
      });
      var real = P.people.filter(function (p) { return !p.open; }), ghost = P.people.filter(function (p) { return p.open; });
      X.sets = [];
      [[real, false], [ghost, true]].forEach(function (s) {
        if (!s[0].length) return;
        var mat = function (r) { return new T.MeshStandardMaterial({ color: 0xffffff, roughness: r, transparent: s[1], opacity: s[1] ? 0.34 : 1, depthWrite: !s[1] }); };
        var a = new T.InstancedMesh(X.body, mat(0.55), s[0].length), h = new T.InstancedMesh(X.head, mat(0.5), s[0].length);
        a.frustumCulled = h.frustumCulled = false;
        a.castShadow = h.castShadow = !s[1]; a.userData.people = h.userData.people = s[0];
        s[0].forEach(function (p, i) {
          var c = p.open ? ctx.color('--m-outline', '#888') : new T.Color(BODY[(p.n.tone || 0) % 6]);
          if (p.n.status === 'leave') c.lerp(ctx.color('--c-surface', '#fff'), 0.55);
          a.setColorAt(i, c); h.setColorAt(i, c.clone().lerp(new T.Color('#fff4e6'), p.open ? 0 : 0.62));
          var o = was[p.id]; p.from = o ? { x: o.x, y: o.y, z: o.z, s: 1 } : { x: p.x, y: p.y, z: p.z, s: 0 };
          X.at[p.id] = p;
        });
        G.add(a, h); X.sets.push([a, h, s[0]]); if (!s[1]) ctx.pickables.push(a, h);
      });
      X.signs = plates(P); G.add(X.signs); X.scene.add(G);
      var w = P.blocks.reduce(function (m, b) { return Math.max(m, Math.abs(b.x) + b.w / 2); }, 1), last = P.blocks.reduce(function (m, b) { return Math.max(m, b.z + b.d / 2); }, 1);
      X.box = [];
      P.blocks.forEach(function (b) { [-1, 1].forEach(function (sx) { [-1, 1].forEach(function (sz) { [0, b.h + 1.2].forEach(function (y) { X.box.push([b.x + sx * b.w / 2, y, b.z + sz * (b.d / 2 - (y ? 0.6 : 0))]); }); }); }); });
      var r = Math.max(w, last) * 1.25 + 3, sc = X.key.shadow.camera;
      sc.left = sc.bottom = -r; sc.right = sc.top = r; sc.near = 0.5; sc.far = r * 4 + 20; sc.updateProjectionMatrix();
      X.key.target.position.set(0, 0, last / 2); X.key.position.set(-r * 0.55, r * 1.15 + 4, last / 2 + r * 0.6);
      X.rim.position.set(r, r * 0.6, -r); X.floor.scale.set(r * 6, r * 6, 1); X.floor.position.set(0, 0, last / 2);
      go(1);
    }

    /* ---- movement: S.t runs 0..1 after each change; nothing is drawn when everything has settled */
    function go(start) { S.t = calm ? 1 : 0; if (!start) S.t = 1; run(); }
    function run() { if (!raf && X && !S.dead) { S.last = 0; raf = requestAnimationFrame(tick); } }
    function tick(now) {
      raf = 0; if (S.dead || !X) return;
      if (!el.isConnected) return api.dispose();
      var dt = Math.min(0.05, S.last ? (now - S.last) / 1000 : 0.016); S.last = now;
      S.t = Math.min(1, S.t + dt / 1.1);
      var d = S.yawTo - S.yaw; S.yaw = Math.abs(d) < 0.002 || calm ? S.yawTo : S.yaw + d * Math.min(1, dt * 9);
      stage.redraw();
      if (S.t < 1 || S.yaw !== S.yawTo) raf = requestAnimationFrame(tick);
    }
    function pose() {
      if (!X || !X.plan) return;
      var T = X.T, m = new T.Matrix4(), q = new T.Quaternion(), v = new T.Vector3(), s = new T.Vector3(), t = S.t === undefined ? 1 : S.t;
      (X.sets || []).forEach(function (set) {
        set[2].forEach(function (p, i) {
          var wait = p.from.s ? 0 : Math.min(0.45, p.block.level * 0.13), k = ease(Math.max(0, Math.min(1, (t - wait) / (1 - wait)))), size = p.from.s + (1 - p.from.s) * k;
          var hop = p.from.s ? Math.sin(k * Math.PI) * Math.min(0.9, Math.hypot(p.x - p.from.x, p.z - p.from.z) * 0.16) : 0, tall = p.id === S.sel ? 1.12 : 1;
          v.set(p.from.x + (p.x - p.from.x) * k, p.from.y + (p.y - p.from.y) * k + hop, p.from.z + (p.z - p.from.z) * k);
          if (S.carry === p && S.at) { v.copy(S.at); tall = 1.12; }
          s.setScalar(Math.max(0.001, size * tall)); m.compose(v, q, s); set[0].setMatrixAt(i, m);
          v.y += 0.93 * size * tall; m.compose(v, q, s); set[1].setMatrixAt(i, m);
        });
        set[0].instanceMatrix.needsUpdate = set[1].instanceMatrix.needsUpdate = true;
        set[0].computeBoundingSphere(); set[1].computeBoundingSphere();
      });
      if (X.signs) X.signs.material.opacity = Math.max(0, Math.min(1, (t - 0.35) / 0.4));
      var on = S.carry ? S.over : X.at[S.sel]; X.ring.visible = !!on; if (on) X.ring.position.set(on.x, on.y + 0.04, on.z);
      aim();
    }
    function aim() {   // look from the chosen side, as near as the whole model allows, with the model centred
      if (!X || !X.box) return;
      var c = X.ctx.camera, tilt = 0.68, tan = Math.tan(c.fov * Math.PI / 360), ax = tan * c.aspect * 0.95, ay = tan * 0.92;
      var sy = Math.sin(S.yaw), cy = Math.cos(S.yaw), st = Math.sin(tilt), ct = Math.cos(tilt);
      // camera axes: right, up, back
      var R = [cy, 0, -sy], U = [-sy * st, ct, -cy * st], B = [sy * ct, st, cy * ct];
      var pts = X.box.map(function (p) { return [R, U, B].map(function (a) { return a[0] * p[0] + a[1] * p[1] + a[2] * p[2]; }); });
      // tightest frustum around the points: each side gives x <= ax * (dist - z)
      var lx = -1e9, rx = -1e9, uy = -1e9, dy = -1e9;
      pts.forEach(function (p) { rx = Math.max(rx, p[0] + ax * p[2]); lx = Math.max(lx, -p[0] + ax * p[2]); uy = Math.max(uy, p[1] + ay * p[2]); dy = Math.max(dy, -p[1] + ay * p[2]); });
      var x = (rx - lx) / 2, y = (uy - dy) / 2, d = Math.max((rx + lx) / 2 / ax, (uy + dy) / 2 / ay, 6 + Math.max.apply(null, pts.map(function (p) { return p[2]; })));
      c.position.set(R[0] * x + U[0] * y + B[0] * d, R[1] * x + U[1] * y + B[1] * d, R[2] * x + U[2] * y + B[2] * d);
      c.up.set(U[0], U[1], U[2]); c.lookAt(c.position.x - B[0], c.position.y - B[1], c.position.z - B[2]); c.updateMatrixWorld();
    }

    /* ---- drag sideways to turn (up and down still scrolls the page) */
    function limit(y) { return Math.max(-1.05, Math.min(1.05, y)); }
    function near(e, max, skip) {   // the person nearest to the pointer, within max pixels
      var T = X.T, r = X.ctx.renderer.domElement.getBoundingClientRect(), v = new T.Vector3(), best = null, d0 = max;
      (X.plan ? X.plan.people : []).forEach(function (p) {
        if (p.open || p === skip) return;
        v.set(p.x, p.y + 0.35, p.z + 0.2).project(X.ctx.camera);
        var d = Math.hypot(r.left + (v.x + 1) / 2 * r.width - e.clientX, r.top + (1 - v.y) / 2 * r.height - e.clientY);
        if (d < d0) { d0 = d; best = p; }
      });
      return best;
    }
    function carry(e, p) {   // pick a figure up and set it down on its new manager
      var T = X.T, ray = new T.Raycaster(), floor = new T.Plane(new T.Vector3(0, 1, 0), -(p.y + 0.55)), at = new T.Vector3(), x0 = e.clientX, y0 = e.clientY;
      function move(ev) {
        if (!X) return;
        if (!S.carry && Math.hypot(ev.clientX - x0, ev.clientY - y0) < 6) return;
        var r = X.ctx.renderer.domElement.getBoundingClientRect();
        ray.setFromCamera(new T.Vector2((ev.clientX - r.left) / r.width * 2 - 1, 1 - (ev.clientY - r.top) / r.height * 2), X.ctx.camera);
        if (!ray.ray.intersectPlane(floor, at)) return;
        dragged = true; S.carry = p; S.at = at; S.over = near(ev, 60, p); S.t = 1; el.style.cursor = 'grabbing';
        stage.redraw();
      }
      function up(ev) {
        window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up);
        el.style.cursor = '';
        var over = S.over, held = S.carry; S.carry = S.over = null;
        setTimeout(function () { dragged = false; }, 30);
        if (!held || !X) return;
        X.plan.people.forEach(function (q) { q.from = { x: q.x, y: q.y, z: q.z, s: 1 }; });
        p.from = { x: S.at.x, y: S.at.y, z: S.at.z, s: 1 };
        go(1);   // walks back, unless the new data arrives and sends it to its new team
        if (over && ev.type === 'pointerup') { X.at[p.id] = { x: S.at.x, y: S.at.y, z: S.at.z }; opts.onMove(p.id, over.id); }
      }
      window.addEventListener('pointermove', move); window.addEventListener('pointerup', up); window.addEventListener('pointercancel', up);
    }
    function down(e) {
      if (e.target.closest('a,button,input,select')) return;
      var p = opts.onMove && S.movable && e.pointerType !== 'touch' && e.button === 0 ? near(e, 34) : null;
      if (p) { e.preventDefault(); return carry(e, p); }
      var x0 = e.clientX, y0 = S.yaw; dragged = false;
      function move(ev) { var dx = ev.clientX - x0; if (Math.abs(dx) > 5) dragged = true; if (dragged) { S.yawTo = S.yaw = limit(y0 - dx * 0.006); if (stage) stage.redraw(); } }
      function up() { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up);  setTimeout(function () { dragged = false; }, 30); }
      window.addEventListener('pointermove', move); window.addEventListener('pointerup', up); window.addEventListener('pointercancel', up);
    }

    var api = {
      data: function (json) { S.data = typeof json === 'string' ? JSON.parse(json) : json; if (X) draw(); },
      focus: function (id) { S.focus = id || ''; if (X && S.data) draw(); },
      select: function (id) { S.sel = id || ''; run(); },
      movable: function (on) { S.movable = !!on; },
      turn: function (step) { S.yawTo = limit(S.yawTo + step); run(); },
      spots: function () {   // where everyone stands on the screen (tests)
        var o = {}, r = X.ctx.renderer.domElement.getBoundingClientRect();
        X.plan.people.forEach(function (p) { var v = new X.T.Vector3(p.x, p.y + 0.35, p.z + 0.2).project(X.ctx.camera); o[p.n.name] = [r.left + (v.x + 1) / 2 * r.width, r.top + (1 - v.y) / 2 * r.height]; });
        return o;
      },
      info: function () { return X ? { calls: X.ctx.renderer.info.render.calls, tris: X.ctx.renderer.info.render.triangles, people: X.plan ? X.plan.people.length : 0 } : null; },
      dispose: function () { S.dead = true; watch.disconnect(); wide.removeEventListener('change', retheme); cancelAnimationFrame(raf); if (stage) stage.dispose(); }
    };
    stage = window.ND.stage(el, { build: build, fov: 30, still: true });
    el.__model = api;
    return api;
  };
})();
