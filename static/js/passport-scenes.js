/* Player passport designs, built from Taqseema's identity: each is a calm interactive background drawn on a canvas.
   Any <canvas data-tq-scene> is mounted. Its scene is the attribute's value, or else the data-design of the
   nearest element that has one (and it follows that attribute when the player picks another design).
   Scenes pause off screen and in background tabs; with reduced motion they draw a single still frame. */
(function () {
  "use strict";
  var calm = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  var TAU = Math.PI * 2;
  function rnd(a, b) { return a + Math.random() * (b - a); }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }

  var scenes = {};

  /* Shared pieces of the Taqseema look. */
  function grain(s, tone) {  // a fine film grain, drawn once per size
    var g = document.createElement("canvas"), c = g.getContext("2d");
    g.width = 160; g.height = 160;
    for (var i = 0; i < 2600; i++) { c.fillStyle = "rgba(" + tone + "," + (Math.random() * .09).toFixed(3) + ")"; c.fillRect(Math.random() * 160, Math.random() * 160, 1, 1); }
    return g;
  }
  function paintGrain(c, s) { if (!s.grainPat) s.grainPat = c.createPattern(s.grain, "repeat"); c.fillStyle = s.grainPat; c.fillRect(0, 0, s.w, s.h); }
  function glow(c, x, y, r, rgb, a) {
    var g = c.createRadialGradient(x, y, 0, x, y, r); g.addColorStop(0, "rgba(" + rgb + "," + a + ")"); g.addColorStop(1, "rgba(" + rgb + ",0)");
    c.fillStyle = g; c.fillRect(0, 0, c.canvas.width, c.canvas.height);
  }
  function slash(c, x, w, h, fill) {  // the hero's slanted band: polygon(35% 0, 100% 0, 65% 100%, 0 100%)
    c.fillStyle = fill; c.beginPath(); c.moveTo(x + w * .35, 0); c.lineTo(x + w, 0); c.lineTo(x + w * .65, h); c.lineTo(x, h); c.closePath(); c.fill();
  }
  function follow(s) {  // a calm parallax value, -0.5..0.5, that eases towards the pointer
    var tx = s.inside ? s.mx / s.w - .5 : 0, ty = s.inside ? s.my / s.h - .5 : 0;
    s.px = (s.px || 0) + (tx - (s.px || 0)) * .05; s.py = (s.py || 0) + (ty - (s.py || 0)) * .05;
  }

  /* ---- تقسيمة: the homepage hero — night, a violet glow and the two diagonal slashes, which drift with the pointer ---- */
  scenes.signature = {
    init: function (s) { s.grain = grain(s, "255,255,255"); s.grainPat = null; },
    draw: function (c, s, t) {
      var w = s.w, h = s.h; follow(s);
      c.fillStyle = "#07060B"; c.fillRect(0, 0, w, h);
      glow(c, w * .85, 0, Math.max(w, h) * .8, "123,60,255", .42);
      glow(c, 0, h, Math.max(w, h) * .7, "25,242,180", .12);
      c.globalCompositeOperation = "screen";
      var W = Math.max(w * .34, 120), x = w - W * .82 + s.px * 40 + Math.sin(t * .25) * 6;
      var g = c.createLinearGradient(0, 0, 0, h); g.addColorStop(0, "rgba(123,60,255,.5)"); g.addColorStop(1, "rgba(25,242,180,.22)");
      slash(c, x, W, h, g);
      slash(c, w * .58 - Math.max(w * .1, 36) + s.px * 70, Math.max(w * .1, 36), h, "rgba(25,242,180,.26)");
      var k = (t * .12) % 1.6;  // a light passing down the wide slash now and then
      if (k < 1) { var lg = c.createLinearGradient(0, h * (k - .2), 0, h * k); lg.addColorStop(0, "rgba(255,255,255,0)"); lg.addColorStop(1, "rgba(255,255,255,.12)"); slash(c, x, W, h, lg); }
      c.globalCompositeOperation = "source-over";
      paintGrain(c, s);
    }
  };

  /* ---- الشعار: the logo's dashed ring, drawn large; it turns slowly and leans towards the pointer ---- */
  scenes.ring = {
    init: function (s) { s.grain = grain(s, "255,255,255"); s.grainPat = null; s.spin = 0; },
    draw: function (c, s, t) {
      var w = s.w, h = s.h; follow(s);
      c.fillStyle = "#07060B"; c.fillRect(0, 0, w, h);
      var R = Math.min(w * .42, h * .62), cx = w * .2 + s.px * 30, cy = h * .5 + s.py * 24;
      glow(c, cx, cy, R * 2.2, "123,60,255", .38);
      var aim = s.inside ? Math.atan2(s.my - cy, s.mx - cx) : -2.1;
      s.spin += (aim - s.spin) * .02;
      var rot = s.spin + t * .06, lw = R * .2, n = 6, seg = TAU / n;
      for (var k = 1; k <= 3; k++) { c.strokeStyle = "rgba(255,255,255," + (.05 / k).toFixed(3) + ")"; c.lineWidth = 1; c.beginPath(); c.arc(cx, cy, R * (1 + k * .28), 0, TAU); c.stroke(); }
      c.lineCap = "round"; c.lineWidth = lw;
      for (var i = 0; i < n; i++) {  // white dashes, one of them mint, as in the logo
        var a0 = rot + i * seg + seg * .1, a1 = a0 + seg * .5;
        c.strokeStyle = i === 0 ? "#19F2B4" : "rgba(255,255,255,.1)";
        if (i === 0) { c.shadowColor = "rgba(25,242,180,.6)"; c.shadowBlur = lw; }
        c.beginPath(); c.arc(cx, cy, R, a0, a1); c.stroke(); c.shadowBlur = 0;
      }
      c.fillStyle = "#19F2B4"; c.beginPath(); c.arc(cx, cy, R * .3, 0, TAU); c.fill();
      glow(c, cx, cy, R * .7, "25,242,180", .15);
      paintGrain(c, s);
    }
  };

  /* ---- البنفسجي: the violet band from the end of the homepage, its stripes running; the pointer pushes them ---- */
  scenes.stripes = {
    init: function (s) { s.grain = grain(s, "255,255,255"); s.grainPat = null; s.off = 0; },
    draw: function (c, s, t) {
      var w = s.w, h = s.h, band = Math.max(28, Math.min(60, w / 12)); follow(s);
      c.fillStyle = "#7B3CFF"; c.fillRect(0, 0, w, h);
      s.off = (t * band / 6 + s.px * band * 1.5);
      c.save(); c.translate(w / 2, h / 2); c.rotate(-25 * Math.PI / 180);
      var span = Math.hypot(w, h);
      c.fillStyle = "rgba(255,255,255,.07)";
      for (var x = -span - (s.off % (band * 2)); x < span; x += band * 2) c.fillRect(x, -span, band, span * 2);
      c.restore();
      slash(c, w * .04 + s.px * 30, Math.max(w * .09, 30), h, "rgba(25,242,180,.55)");
      var v = c.createLinearGradient(0, 0, 0, h); v.addColorStop(0, "rgba(40,10,110,0)"); v.addColorStop(1, "rgba(40,10,110,.45)");
      c.fillStyle = v; c.fillRect(0, 0, w, h);
      paintGrain(c, s);
    }
  };

  /* ---- الملعب: the "pitch" theme — night grass and fine pitch markings; a light runs the lines and the pointer lights them up ---- */
  scenes.field = {
    init: function (s) { s.grain = grain(s, "255,255,255"); s.grainPat = null; },
    lines: function (c, s, m) {
      var w = s.w, h = s.h, bw = Math.min(w * .16, 150), bh = h * .56, sb = bw * .4, sh = h * .26;
      c.strokeRect(m, m, w - 2 * m, h - 2 * m);
      c.beginPath(); c.moveTo(w / 2, m); c.lineTo(w / 2, h - m); c.stroke();
      c.beginPath(); c.arc(w / 2, h / 2, Math.min(w, h) * .17, 0, TAU); c.stroke();
      c.strokeRect(m, h / 2 - bh / 2, bw, bh); c.strokeRect(w - m - bw, h / 2 - bh / 2, bw, bh);
      c.strokeRect(m, h / 2 - sh / 2, sb, sh); c.strokeRect(w - m - sb, h / 2 - sh / 2, sb, sh);
      c.beginPath(); c.arc(m + bw, h / 2, Math.min(w, h) * .1, -1.1, 1.1); c.stroke();
      c.beginPath(); c.arc(w - m - bw, h / 2, Math.min(w, h) * .1, Math.PI - 1.1, Math.PI + 1.1); c.stroke();
    },
    draw: function (c, s, t) {
      var w = s.w, h = s.h, m = Math.max(10, Math.min(w, h) * .06); follow(s);
      c.fillStyle = "#050C09"; c.fillRect(0, 0, w, h);
      var band = Math.max(30, w / 12);
      for (var x = 0, k = 0; x < w; x += band, k++) if (k % 2) { c.fillStyle = "rgba(255,255,255,.018)"; c.fillRect(x, 0, band, h); }
      glow(c, w * .5 + s.px * 60, h * .5 + s.py * 40, Math.max(w, h) * .7, "47,107,255", .14);
      c.strokeStyle = "rgba(25,242,180,.2)"; c.lineWidth = 1.2; this.lines(c, s, m);
      if (s.inside) {  // the pointer is a torch on the markings
        c.save(); c.beginPath(); c.arc(s.mx, s.my, Math.min(w, h) * .35, 0, TAU); c.clip();
        glow(c, s.mx, s.my, Math.min(w, h) * .35, "25,242,180", .1);
        c.strokeStyle = "rgba(25,242,180,.75)"; c.lineWidth = 1.6; this.lines(c, s, m); c.restore();
      }
      var per = 2 * (w + h - 4 * m), d = (t * 90) % per, px, py;  // a light that runs round the touchline
      if (d < w - 2 * m) { px = m + d; py = m; } else if ((d -= w - 2 * m) < h - 2 * m) { px = w - m; py = m + d; }
      else if ((d -= h - 2 * m) < w - 2 * m) { px = w - m - d; py = h - m; } else { d -= w - 2 * m; px = m; py = h - m - d; }
      glow(c, px, py, 46, "25,242,180", .55);
      paintGrain(c, s);
    }
  };

  /* ---- النعناعي: a halftone of mint dots fading across the night; dots swell where the pointer passes ---- */
  scenes.mint = {
    init: function (s) { s.grain = grain(s, "255,255,255"); s.grainPat = null; s.gap = s.small ? 9 : 16; },
    draw: function (c, s, t) {
      var w = s.w, h = s.h, gap = s.gap, reach = Math.min(w, h) * .32; follow(s);
      c.fillStyle = "#07060B"; c.fillRect(0, 0, w, h);
      glow(c, 0, h, Math.max(w, h) * .9, "25,242,180", .16);
      glow(c, w, 0, Math.max(w, h) * .6, "123,60,255", .22);
      for (var y = gap / 2; y < h; y += gap) for (var x = gap / 2; x < w; x += gap) {
        var f = clamp(1 - (x / w * .65 + (1 - y / h) * .55) + Math.sin(t * .8 + x * .012 + y * .01) * .06, 0, 1), r = f * gap * .36;
        if (s.inside) { var d = Math.hypot(x - s.mx, y - s.my); if (d < reach) r += (1 - d / reach) * gap * .3; }
        if (r < .35) continue;
        c.fillStyle = "rgba(25,242,180," + (.25 + f * .55).toFixed(3) + ")"; c.beginPath(); c.arc(x, y, r, 0, TAU); c.fill();
      }
      paintGrain(c, s);
    }
  };

  /* ---- الرملي: the "sand" theme — warm paper, the slashes in terracotta and green, drifting with the pointer ---- */
  scenes.sand = {
    init: function (s) { s.grain = grain(s, "60,40,20"); s.grainPat = null; },
    draw: function (c, s, t) {
      var w = s.w, h = s.h; follow(s);
      c.fillStyle = "#F6F0E6"; c.fillRect(0, 0, w, h);
      glow(c, w * .85, 0, Math.max(w, h) * .8, "176,68,28", .14);
      var W = Math.max(w * .3, 110), x = w - W * .8 + s.px * 40 + Math.sin(t * .25) * 6;
      var g = c.createLinearGradient(0, 0, 0, h); g.addColorStop(0, "rgba(176,68,28,.32)"); g.addColorStop(1, "rgba(176,68,28,.08)");
      slash(c, x, W, h, g);
      slash(c, w * .6 - Math.max(w * .08, 30) + s.px * 70, Math.max(w * .08, 30), h, "rgba(10,127,91,.16)");
      c.strokeStyle = "rgba(35,25,15,.07)"; c.lineWidth = 1;
      for (var i = 0; i < 6; i++) { var yy = h * (.15 + i * .14) + s.py * 10; c.beginPath(); c.moveTo(0, yy); c.lineTo(w, yy); c.stroke(); }
      paintGrain(c, s);
    }
  };

  /* ---- the engine ---- */
  var mounted = [];
  function mount(canvas) {
    if (canvas.__tq || !canvas.getContext) return;
    canvas.__tq = true;
    var ctx = canvas.getContext("2d"), dpr = Math.min(2, window.devicePixelRatio || 1);
    var host = canvas.parentElement && canvas.parentElement.closest("[data-design]");
    var s = { w: 0, h: 0, mx: -1, my: -1, inside: false, on: false, visible: true, last: 0, t0: performance.now() }, scene = null, current = "";
    function name() { var n = canvas.getAttribute("data-tq-scene") || (host && host.getAttribute("data-design")) || "signature"; return scenes[n] ? n : "signature"; }
    function draw(t) { if (!s.w || !scene) return; ctx.save(); scene.draw(ctx, s, t); ctx.restore(); }
    function pick(force) {
      var n = name();
      if (n !== current || force) { current = n; scene = scenes[n]; s.small = s.w < 260; if (s.w) scene.init(s); }
      if (calm) draw(3);
    }
    function resize() {
      var r = canvas.getBoundingClientRect();
      if (!r.width || !r.height) { s.w = 0; run(); return; }
      if (Math.round(r.width) === Math.round(s.w) && Math.round(r.height) === Math.round(s.h)) return;
      s.w = r.width; s.h = r.height;
      canvas.width = Math.round(r.width * dpr); canvas.height = Math.round(r.height * dpr); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      pick(true); run();
    }
    function loop(now) {
      if (!s.on) return;
      var t = (now - s.t0) / 1000;
      if (now - s.last > 2500) {  // nobody is pointing (a phone has no mouse): the phone's tilt, or a slow wander, leads
        if (now - tilt.at < 1000) { s.mx = s.w * tilt.x; s.my = s.h * tilt.y; }
        else { s.mx = s.w * (.5 + .34 * Math.sin(t * .37)); s.my = s.h * (.5 + .3 * Math.sin(t * .29 + 1.2)); }
        s.inside = true;
      }
      draw(t); requestAnimationFrame(loop);
    }
    function run() {
      var want = !calm && s.visible && s.w > 0 && !document.hidden;
      if (want && !s.on) { s.on = true; requestAnimationFrame(loop); } else if (!want) s.on = false;
    }
    s.point = function (x, y) {
      var r = canvas.getBoundingClientRect();
      var mx = x - r.left, my = y - r.top, inside = mx >= 0 && my >= 0 && mx <= r.width && my <= r.height;
      if (inside) { s.mx = mx; s.my = my; s.inside = true; s.last = performance.now(); }
      return inside;
    };
    s.tap = function (x, y) { if (s.point(x, y) && scene && scene.burst && !calm) scene.burst(s, s.mx, s.my); };
    s.out = function () { s.last = 0; };
    s.run = run;
    if ("ResizeObserver" in window) new ResizeObserver(resize).observe(canvas); else window.addEventListener("resize", resize);
    if ("IntersectionObserver" in window) new IntersectionObserver(function (es) { s.visible = es[0].isIntersecting; run(); }).observe(canvas);
    if (host && "MutationObserver" in window) new MutationObserver(function () { pick(false); }).observe(host, { attributes: true, attributeFilter: ["data-design"] });
    mounted.push(s);
    resize(); pick(true); run();
  }

  var tilt = { x: .5, y: .5, at: 0 };
  window.addEventListener("pointermove", function (e) { mounted.forEach(function (s) { s.point(e.clientX, e.clientY); }); }, { passive: true });
  // a finger dragging on a phone (pointer events stop once the page starts to scroll; touch events keep coming)
  window.addEventListener("touchmove", function (e) { var p = e.touches[0]; if (p) mounted.forEach(function (s) { s.point(p.clientX, p.clientY); }); }, { passive: true });
  window.addEventListener("pointerdown", function (e) { mounted.forEach(function (s) { s.tap(e.clientX, e.clientY); }); });
  // tilting the phone moves the design (iPhone asks for permission once, on the first tap)
  window.addEventListener("deviceorientation", function (e) {
    if (e.gamma == null || e.beta == null) return;
    tilt.x = clamp(.5 + e.gamma / 50, 0, 1); tilt.y = clamp(.5 + (e.beta - 50) / 50, 0, 1); tilt.at = performance.now();
  });
  if (window.DeviceOrientationEvent && typeof DeviceOrientationEvent.requestPermission === "function") {
    window.addEventListener("pointerup", function ask() {
      window.removeEventListener("pointerup", ask);
      DeviceOrientationEvent.requestPermission().catch(function () {});
    });
  }
  document.addEventListener("pointerleave", function () { mounted.forEach(function (s) { s.out(); }); });
  document.addEventListener("visibilitychange", function () { mounted.forEach(function (s) { s.run(); }); });

  function start() { document.querySelectorAll("canvas[data-tq-scene]").forEach(mount); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
  window.TQScenes = { mount: mount, names: Object.keys(scenes) };
})();
