(function () {
  "use strict";
  var reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var small = matchMedia("(max-width: 700px)").matches;
  var root = document.documentElement;

  var nav = document.querySelector("[data-nav]");
  var toggle = document.querySelector("[data-nav-toggle]");
  if (toggle) {
    toggle.addEventListener("click", function () {
      var open = root.classList.toggle("nav-open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
    document.querySelectorAll(".nav__menu a").forEach(function (a) {
      a.addEventListener("click", function () { root.classList.remove("nav-open"); toggle.setAttribute("aria-expanded", "false"); });
    });
  }

  document.querySelectorAll(".toast").forEach(function (t, i) {
    function close() { t.classList.add("is-out"); setTimeout(function () { t.remove(); }, 400); }
    var b = t.querySelector("[data-dismiss]"); if (b) b.addEventListener("click", close);
    setTimeout(close, 6000 + i * 600);
  });

  document.querySelectorAll("[data-split]").forEach(function (el) {
    var i = 0;
    (function walk(node) {
      Array.from(node.childNodes).forEach(function (c) {
        if (c.nodeType === 3) {
          var frag = document.createDocumentFragment();
          c.textContent.split(/(\s+)/).forEach(function (t) {
            if (!t) return;
            if (/^\s+$/.test(t)) { frag.appendChild(document.createTextNode(t)); return; }
            var o = document.createElement("span"); o.className = "sw";
            var s = document.createElement("span"); s.textContent = t; s.style.setProperty("--i", i++);
            o.appendChild(s); frag.appendChild(o);
          });
          c.replaceWith(frag);
        } else if (c.nodeType === 1 && c.tagName !== "BR") { walk(c); }
      });
    })(el);
  });

  var reveal = document.querySelectorAll("[data-r], [data-split]");
  if (reduce || !("IntersectionObserver" in window)) reveal.forEach(function (e) { e.classList.add("in"); });
  else {
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } });
    }, { threshold: .12 });
    reveal.forEach(function (e) { io.observe(e); });
  }

  if ("IntersectionObserver" in window) {
    var cio = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        if (!e.isIntersecting) return; cio.unobserve(e.target);
        var el = e.target, raw = el.dataset.count, to = parseFloat(raw), dec = (raw.split(".")[1] || "").length, t0 = performance.now();
        if (reduce) { el.textContent = raw; return; }
        (function tick(now) {
          var k = Math.min(1, (now - t0) / 1600), ease = 1 - Math.pow(1 - k, 4);
          el.textContent = (to * ease).toFixed(dec);
          if (k < 1) requestAnimationFrame(tick);
        })(t0);
      });
    }, { threshold: .6 });
    document.querySelectorAll("[data-count]").forEach(function (e) { cio.observe(e); });
  }

  document.querySelectorAll("video[data-src]").forEach(function (v) {
    if (reduce) return;
    v.src = small && v.dataset.srcSm ? v.dataset.srcSm : v.dataset.src;
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (es) { es[0].isIntersecting ? v.play().catch(function () {}) : v.pause(); }).observe(v);
    }
  });

  var scenes = document.querySelectorAll("[data-p]");
  var steps = document.querySelectorAll("[data-step]");
  var spies = Array.from(document.querySelectorAll("[data-spy]")).map(function (a) { return [a, document.getElementById(a.dataset.spy)]; }).filter(function (x) { return x[1]; });
  var homeLink = document.querySelector(".nav__links a:not([data-spy])");
  function onScroll() {
    var y = scrollY, vh = innerHeight, max = document.documentElement.scrollHeight - vh;
    if (nav) { nav.classList.toggle("is-solid", y > 30); nav.style.setProperty("--scroll", max > 0 ? (y / max).toFixed(4) : 0); }
    scenes.forEach(function (s) {
      var r = s.getBoundingClientRect(), p = (vh * .8 - r.top) / (r.height + vh * .3);
      s.style.setProperty("--p", reduce ? 1 : Math.min(1, Math.max(0, p)).toFixed(4));
    });
    steps.forEach(function (s) { s.classList.toggle("on", s.getBoundingClientRect().top < vh * .7); });
    var current = null;
    spies.forEach(function (x) { if (x[1].getBoundingClientRect().top < vh * .4) current = x[0]; });
    spies.forEach(function (x) { x[0].classList.toggle("is-active", x[0] === current); });
    if (homeLink && spies.length) homeLink.classList.toggle("is-active", !current);
  }
  addEventListener("scroll", onScroll, { passive: true });
  addEventListener("resize", onScroll);
  onScroll();

  document.querySelectorAll("[data-toggle-password]").forEach(function (btn) {
    var input = btn.parentNode.querySelector("input");
    btn.addEventListener("click", function () {
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.setAttribute("aria-pressed", show ? "true" : "false");
      btn.setAttribute("aria-label", show ? "إخفاء كلمة المرور" : "إظهار كلمة المرور");
      input.focus();
    });
  });

  document.querySelectorAll(".file-pick input[type=file]").forEach(function (input) {
    var name = input.parentNode.querySelector("[data-file-name]");
    input.addEventListener("change", function () {
      if (!input.files.length) return;
      name.textContent = input.files[0].name;
      input.parentNode.classList.add("has-file");
    });
  });

  document.querySelectorAll("input[type=range]").forEach(function (r) {
    var out = r.closest(".field") && r.closest(".field").querySelector("[data-range-output]");
    if (out) r.addEventListener("input", function () { out.textContent = r.value; });
  });
})();

// Phase 2: stadiums & bookings
(function () {
  "use strict";
  document.querySelectorAll("[data-autosubmit]").forEach(function (el) {
    el.addEventListener("change", function () { el.form.submit(); });
  });

  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (!confirm(form.dataset.confirm)) e.preventDefault();
    });
  });
  // A submit button can ask for its own confirmation (e.g. "save" vs "save and confirm" in one form).
  document.querySelectorAll("button[data-confirm]").forEach(function (button) {
    button.addEventListener("click", function (e) {
      if (!confirm(button.dataset.confirm)) e.preventDefault();
    });
  });
  // "Select all" for a group of checkboxes: <button data-check-all="field_name">.
  document.querySelectorAll("[data-check-all]").forEach(function (button) {
    button.addEventListener("click", function () {
      var boxes = button.closest("form").querySelectorAll('input[type=checkbox][name="' + button.dataset.checkAll + '"]');
      var all = Array.prototype.every.call(boxes, function (b) { return b.checked; });
      boxes.forEach(function (b) { b.checked = !all; });
    });
  });

  // Send each POST form once. A double-click would otherwise post twice: after a login the second
  // request carries a rotated CSRF token (403), and a second booking request hits the slot just taken.
  // Listens on document so it runs after data-confirm, and skips submits that were cancelled.
  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (e.defaultPrevented || form.method.toLowerCase() !== "post") return;
    if (form.dataset.sending) { e.preventDefault(); return; }
    form.dataset.sending = "1";
    form.setAttribute("aria-busy", "true");
  });
  // Coming back with the Back button restores the page from cache: let its forms be sent again.
  addEventListener("pageshow", function (e) {
    if (!e.persisted) return;
    document.querySelectorAll("form[data-sending]").forEach(function (form) {
      delete form.dataset.sending;
      form.removeAttribute("aria-busy");
    });
  });

  document.querySelectorAll("[data-hours-row]").forEach(function (row) {
    var box = row.querySelector("input[type=checkbox]");
    function sync() { row.classList.toggle("is-closed", box.checked); }
    if (box) { box.addEventListener("change", sync); sync(); }
  });

  document.querySelectorAll("[data-slot-form]").forEach(function (form) {
    var radios = Array.from(form.querySelectorAll("input[name=start]"));
    var count = form.querySelector("[data-slots]");
    var total = form.querySelector("[data-total]");
    var error = form.querySelector("[data-slot-error]");
    var submit = form.querySelector("button[type=submit]");

    // Each slot carries its own price (peak and weekend prices differ), so the total is a sum.
    function update() {
      var n = parseInt(count.value, 10) || 1;
      var picked = radios.findIndex(function (r) { return r.checked; });
      radios.forEach(function (r) { r.parentNode.classList.remove("is-picked"); });
      var ok = true, amount = 0;
      if (picked > -1) {
        for (var i = picked; i < picked + n; i++) {
          if (!radios[i] || radios[i].disabled) { ok = false; break; }
          radios[i].parentNode.classList.add("is-picked");
          amount += parseFloat(radios[i].dataset.price) || 0;
        }
      }
      total.textContent = picked < 0 || !ok ? "—" : (amount % 1 ? amount.toFixed(2) : String(amount));
      error.hidden = ok;
      error.textContent = ok ? "" : "المدة اللي اخترتها تدخل في وقت محجوز أو مقفل أو بعد القفل. قلّل المدة أو اختر وقت ثاني.";
      if (submit) submit.disabled = !ok;
    }
    radios.forEach(function (r) { r.addEventListener("change", update); });
    count.addEventListener("change", update);
    update();
  });

  document.querySelectorAll("[data-print]").forEach(function (b) {
    b.addEventListener("click", function () { print(); });
  });

  // Closure form: hours only matter when the closure isn't for whole days.
  document.querySelectorAll("[data-closure-form]").forEach(function (form) {
    var allDay = form.querySelector("input[name=all_day]");
    var times = form.querySelector("[data-closure-times]");
    if (!allDay || !times) return;
    function sync() { times.hidden = allDay.checked; }
    allDay.addEventListener("change", sync);
    sync();
  });
})();

// Player area
(function () {
  "use strict";
  // Login: focus the field for the chosen method (phone or email).
  document.querySelectorAll("[data-login-form]").forEach(function (form) {
    form.querySelectorAll("input[name=method]").forEach(function (radio) {
      radio.addEventListener("change", function () {
        var box = form.querySelector('[data-method="' + radio.value + '"] input');
        if (box) box.focus();
      });
    });
  });

  // Share: the system share sheet where there is one, otherwise copy the link.
  document.querySelectorAll("[data-share]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var url = btn.dataset.share, note = btn.parentNode.parentNode.querySelector("[data-share-note]") || document.querySelector("[data-share-note]");
      if (navigator.share) {
        navigator.share({ title: btn.dataset.shareTitle || document.title, url: url }).catch(function () {});
        return;
      }
      function shown(text) { if (note) { note.hidden = false; if (text) note.textContent = text; } }
      if (navigator.clipboard) {
        navigator.clipboard.writeText(url).then(function () { shown("انسخ الرابط ✔"); btn.textContent = "انسخ الرابط ✔"; }, function () { shown(); });
      } else { shown(); }
    });
  });

  // Assistant page: example questions, busy state, and keep the latest answer in view.
  var chat = document.querySelector(".chat-page [data-chat-form]");
  if (chat) {
    var box = chat.querySelector("textarea");
    document.querySelectorAll(".chat-page [data-ask]").forEach(function (b) {
      b.addEventListener("click", function () { box.value = b.dataset.ask; chat.requestSubmit ? chat.requestSubmit() : chat.submit(); });
    });
    box.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (box.value.trim()) chat.requestSubmit ? chat.requestSubmit() : chat.submit(); }
    });
    chat.addEventListener("submit", function () {
      var idle = chat.querySelector("[data-idle]"), busy = chat.querySelector("[data-busy]");
      if (idle && busy) { idle.hidden = true; busy.hidden = false; }
    });
    var log = document.querySelector(".chat-page .chat__log");
    if (log) log.scrollTop = log.scrollHeight;
  }

  // Assistant window: the logo button opens a chat panel that talks to the server with fetch.
  var ai = document.querySelector("[data-ai]");
  if (ai) {
    var panel = ai.querySelector("[data-ai-panel]"), body = ai.querySelector("[data-ai-body]");
    var toggle = ai.querySelector("[data-ai-toggle]"), loaded = false, busy = false;
    var headers = { "X-Requested-With": "fetch" };

    function show(html) {
      body.innerHTML = html;
      var log = body.querySelector(".chat__log");
      if (log) log.scrollTop = log.scrollHeight;
      var box = body.querySelector("textarea");
      if (box && !panel.hidden) box.focus();
    }
    function fail() {
      body.insertAdjacentHTML("beforeend", '<p class="alert" role="alert">ما قدرنا نوصل للمساعد، جرّب بعد شوي.</p>');
    }
    function load() {
      fetch(ai.dataset.aiUrl, { headers: headers, credentials: "same-origin" })
        .then(function (r) { if (!r.ok) throw r; return r.text(); })
        .then(function (html) { loaded = true; show(html); }, fail);
    }
    function send(form) {
      if (busy) return;
      busy = true;
      var data = new FormData(form);
      var question = data.get("question");
      var idle = form.querySelector("[data-idle]"), wait = form.querySelector("[data-busy]");
      if (idle && wait) { idle.hidden = true; wait.hidden = false; }
      form.querySelectorAll("textarea, button").forEach(function (el) { el.disabled = true; });
      var log = body.querySelector(".chat__log");
      if (question && log) {
        var li = document.createElement("li");
        li.className = "bubble bubble--user";
        li.innerHTML = '<div class="bubble__text"><p></p></div>';
        li.querySelector("p").textContent = question;
        log.appendChild(li);
        log.scrollTop = log.scrollHeight;
      }
      fetch(form.action, { method: "POST", body: data, headers: headers, credentials: "same-origin" })
        .then(function (r) { if (!r.ok) throw r; return r.text(); })
        .then(show, function () {
          form.querySelectorAll("textarea, button").forEach(function (el) { el.disabled = false; });
          if (idle && wait) { idle.hidden = false; wait.hidden = true; }
          fail();
        })
        .then(function () { busy = false; });
    }
    function setOpen(open) {
      panel.hidden = !open;
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      ai.classList.toggle("is-open", open);
      if (open && !loaded) load();
      if (open) { var box = body.querySelector("textarea"); if (box) box.focus(); } else { toggle.focus(); }
    }

    toggle.addEventListener("click", function () { setOpen(panel.hidden); });
    ai.querySelector("[data-ai-close]").addEventListener("click", function () { setOpen(false); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !panel.hidden) setOpen(false); });
    document.querySelectorAll("[data-ai-open]").forEach(function (a) {
      a.addEventListener("click", function (e) { e.preventDefault(); setOpen(true); });
    });
    ai.querySelector("[data-ai-reset]").addEventListener("submit", function (e) { e.preventDefault(); send(e.target); });
    body.addEventListener("submit", function (e) {
      if (e.target.matches("[data-chat-form]")) { e.preventDefault(); if (e.target.question.value.trim()) send(e.target); }
    });
    body.addEventListener("click", function (e) {
      var chip = e.target.closest("[data-ask]");
      if (!chip) return;
      var form = body.querySelector("[data-chat-form]");
      if (form) { form.question.value = chip.dataset.ask; send(form); }
    });
    body.addEventListener("keydown", function (e) {
      if (e.target.matches("textarea") && e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        if (e.target.value.trim()) send(e.target.form);
      }
    });
  }
})();

/* Appearance: live preview, saved in the browser for visitors and on the account for signed-in users. */
(function () {
  var root = document.documentElement;
  var sys = window.matchMedia ? window.matchMedia("(prefers-color-scheme: light)") : null;
  var colours = { dark: "#07060B", light: "#F4F3F8", pitch: "#050C09", sand: "#F6F0E6" };

  function apply(pref) {
    var theme = pref === "system" ? (sys && sys.matches ? "light" : "dark") : pref;
    if (!colours[theme]) { theme = "dark"; pref = "dark"; }
    root.setAttribute("data-theme", theme);
    root.setAttribute("data-theme-pref", pref);
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", colours[theme]);
    try { localStorage.setItem("km-theme", pref); } catch (e) {}
    document.querySelectorAll("[data-theme-pick]").forEach(function (s) { s.value = pref; });
    document.querySelectorAll("[data-theme-choice]").forEach(function (r) { r.checked = r.value === pref; });
  }

  function token() {
    var field = document.querySelector('input[name="csrfmiddlewaretoken"]');
    if (field) return field.value;
    var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : "";
  }

  apply(root.getAttribute("data-theme-pref") || "dark");
  if (sys && sys.addEventListener) sys.addEventListener("change", function () {
    if (root.getAttribute("data-theme-pref") === "system") apply("system");
  });

  function save(url, pref) {
    if (!url) return;
    var body = new FormData();
    body.append("theme", pref);
    fetch(url, { method: "POST", body: body, credentials: "same-origin", headers: { "X-CSRFToken": token(), "X-Requested-With": "fetch" } })
      .catch(function () {});
  }

  document.querySelectorAll("[data-theme-pick]").forEach(function (select) {
    select.addEventListener("change", function () {
      apply(select.value);
      save(select.getAttribute("data-save-url"), select.value);
    });
  });

  // The navbar switch: light <-> dark. Light-looking themes (light, sand) switch to dark; the rest to light.
  function syncToggle() {
    var light = /^(light|sand)$/.test(root.getAttribute("data-theme"));
    document.querySelectorAll("[data-theme-toggle]").forEach(function (b) {
      b.setAttribute("aria-pressed", light ? "true" : "false");
      b.title = light ? "الوضع النهاري: اضغط لليلي" : "الوضع الليلي: اضغط للنهاري";
    });
  }
  document.querySelectorAll("[data-theme-toggle]").forEach(function (button) {
    button.addEventListener("click", function (event) {
      var next = /^(light|sand)$/.test(root.getAttribute("data-theme")) ? "dark" : "light";
      var swap = function () { apply(next); syncToggle(); };
      var calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      if (document.startViewTransition && !calm) {
        // The new theme spreads out from the switch as a circle.
        var r = button.getBoundingClientRect();
        root.style.setProperty("--vt-x", (r.left + r.width / 2) + "px");
        root.style.setProperty("--vt-y", (r.top + r.height / 2) + "px");
        document.startViewTransition(swap);
      } else {
        swap();
      }
      save(button.getAttribute("data-save-url"), next);
    });
  });
  syncToggle();
  if (sys && sys.addEventListener) sys.addEventListener("change", syncToggle);
  document.querySelectorAll("[data-theme-choice]").forEach(function (radio) {
    radio.addEventListener("change", function () { if (radio.checked) apply(radio.value); });
  });
})();

/* Homepage video reel: muted clips that follow each other, with pause and scene buttons.
   Nothing loads under reduced motion or data saver; the posters stay as the banner. */
(function () {
  var reel = document.querySelector("[data-reel]");
  if (!reel) return;
  var vids = Array.prototype.slice.call(reel.querySelectorAll("video"));
  var ctl = document.querySelector("[data-reel-ctl]");
  var toggle = ctl && ctl.querySelector("[data-reel-toggle]");
  var label = ctl && ctl.querySelector("[data-reel-label]");
  var dots = ctl ? Array.prototype.slice.call(ctl.querySelectorAll("[data-reel-go]")) : [];
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var saver = navigator.connection && navigator.connection.saveData;
  var index = 0, paused = !!(reduce || saver), visible = true;

  function load(v) { if (!v.getAttribute("src")) { v.src = v.getAttribute("data-reel-src"); } }
  function sync() {
    if (toggle) {
      toggle.setAttribute("aria-pressed", paused ? "true" : "false");
      toggle.classList.toggle("is-paused", paused);
      if (label) label.textContent = paused ? "شغّل الفيديو" : "أوقف الفيديو";
    }
    dots.forEach(function (d, k) { if (k === index) d.setAttribute("aria-current", "true"); else d.removeAttribute("aria-current"); });
  }
  function play() {
    var v = vids[index];
    if (paused || !visible) { v.pause(); return; }
    load(v);
    var p = v.play();
    if (p && p.catch) p.catch(function () {});
  }
  function show(n) {
    index = (n + vids.length) % vids.length;
    vids.forEach(function (v, k) { v.classList.toggle("is-on", k === index); if (k !== index) v.pause(); });
    try { vids[index].currentTime = 0; } catch (e) {}
    sync(); play();
  }
  vids.forEach(function (v) {
    v.addEventListener("ended", function () { show(index + 1); });
    v.addEventListener("playing", function () { load(vids[(index + 1) % vids.length]); }, { once: true });
    v.addEventListener("error", function () { if (vids.length > 1 && !paused) show(index + 1); });
  });
  if (vids.length === 1) vids[0].loop = true;
  if (ctl) {
    ctl.hidden = false;
    if (toggle) toggle.addEventListener("click", function () { paused = !paused; sync(); play(); });
    dots.forEach(function (d) { d.addEventListener("click", function () { show(parseInt(d.getAttribute("data-reel-go"), 10)); }); });
  }
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(function (es) { visible = es[0].isIntersecting; play(); }).observe(reel);
  }
  sync(); play();
})();

/* Homepage: city tabs for upcoming matches, and role cards that lean toward the pointer. */
(function () {
  var board = document.querySelector("[data-cityb]");
  if (board) {
    var tabs = Array.prototype.slice.call(board.querySelectorAll('[role="tab"]'));
    var select = function (tab) {
      tabs.forEach(function (t) {
        var on = t === tab;
        t.setAttribute("aria-selected", on ? "true" : "false");
        t.tabIndex = on ? 0 : -1;
        document.getElementById(t.getAttribute("aria-controls")).hidden = !on;
      });
    };
    tabs.forEach(function (tab, i) {
      tab.addEventListener("click", function () { select(tab); });
      tab.addEventListener("keydown", function (e) {
        // RTL: the left arrow moves to the next tab.
        var step = { ArrowLeft: 1, ArrowRight: -1, Home: -i, End: tabs.length - 1 - i }[e.key];
        if (step === undefined) return;
        e.preventDefault();
        var next = tabs[(i + step + tabs.length) % tabs.length];
        select(next);
        next.focus();
      });
    });
  }

  if (window.matchMedia && (window.matchMedia("(prefers-reduced-motion: reduce)").matches || !window.matchMedia("(hover: hover)").matches)) return;
  document.querySelectorAll("[data-tilt]").forEach(function (card) {
    card.addEventListener("pointermove", function (e) {
      var r = card.getBoundingClientRect();
      var x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
      card.style.setProperty("--ry", ((x - 0.5) * 10).toFixed(2) + "deg");
      card.style.setProperty("--rx", ((0.5 - y) * 10).toFixed(2) + "deg");
      card.style.setProperty("--mx", (x * 100).toFixed(1) + "%");
      card.style.setProperty("--my", (y * 100).toFixed(1) + "%");
    });
    card.addEventListener("pointerleave", function () {
      card.style.removeProperty("--rx");
      card.style.removeProperty("--ry");
    });
  });
})();

/* Page-change screen: shown when a link or form inside the site opens another page, and kept up on the new page
   until it's ready. Fast pages never see it (it waits a moment before showing). */
(function () {
  var root = document.documentElement;
  if (!document.querySelector("[data-loader]")) return;
  var timer = null, safety = null;

  function show() {
    clearTimeout(timer);
    timer = setTimeout(function () {
      root.classList.add("km-loading");
      try { sessionStorage.setItem("km-nav", "1"); } catch (e) {}
    }, 140);
    clearTimeout(safety);
    safety = setTimeout(hide, 7000);  // a download or a cancelled navigation never leaves it up
  }
  function hide() {
    clearTimeout(timer);
    clearTimeout(safety);
    root.classList.remove("km-loading");
    try { sessionStorage.removeItem("km-nav"); } catch (e) {}
  }

  // The new page: hold the screen briefly so the logo finishes a beat, then fade it out.
  if (root.classList.contains("km-arriving")) {
    var ready = function () { setTimeout(function () { root.classList.remove("km-arriving"); }, 260); };
    if (document.readyState === "complete") ready(); else window.addEventListener("load", ready);
    setTimeout(function () { root.classList.remove("km-arriving"); }, 2500);
  }
  window.addEventListener("pageshow", function (e) { if (e.persisted) { hide(); root.classList.remove("km-arriving"); } });

  document.addEventListener("click", function (e) {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    var a = e.target.closest && e.target.closest("a[href]");
    if (!a || a.hasAttribute("download") || a.hasAttribute("data-no-loader")) return;
    if (a.target && a.target !== "_self") return;
    var url;
    try { url = new URL(a.href, location.href); } catch (err) { return; }
    if (url.origin !== location.origin || !/^https?:$/.test(url.protocol)) return;
    if (url.pathname === location.pathname && url.search === location.search && url.hash) return;  // same page, another section
    if (/\.(png|jpe?g|pdf|csv|zip|mp4|svg)$/i.test(url.pathname) || /\/(file|download|export|spec)\b/.test(url.pathname)) return;
    // Let other handlers decide first: if one cancels the click, nothing happens.
    setTimeout(function () { if (!e.defaultPrevented) show(); }, 0);
  });

  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (form.hasAttribute("data-no-loader") || (form.target && form.target !== "_self")) return;
    setTimeout(function () { if (!e.defaultPrevented) show(); }, 0);
  });
})();

(function () {
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function slide(box, pillClass) {
    var on = box.querySelector(".is-on");
    if (!on) return;
    var pill = document.createElement("span");
    pill.className = pillClass;
    box.prepend(pill);
    box.classList.add("has-pill");
    function place(el) {
      pill.style.width = el.offsetWidth + "px";
      pill.style.height = el.offsetHeight + "px";
      pill.style.transform = "translate(" + el.offsetLeft + "px, " + el.offsetTop + "px)";
    }
    place(on);
    box.querySelectorAll("a").forEach(function (a) {
      a.addEventListener("mouseenter", function () { place(a); });
      a.addEventListener("focus", function () { place(a); });
      a.addEventListener("click", function () { on = a; place(a); });
    });
    box.addEventListener("mouseleave", function () { place(on); });
    window.addEventListener("resize", function () { place(on); });
  }
  document.querySelectorAll(".o-nav").forEach(function (n) { slide(n, "o-nav__pill"); });
  document.querySelectorAll(".tabs").forEach(function (n) { slide(n, "tabs__pill"); });
  document.querySelectorAll(".cat-pills").forEach(function (n) { slide(n, "cat-pills__pill"); });

  var greet = document.querySelector("[data-greet]");
  if (greet) {
    var h = new Date().getHours();
    greet.textContent = h < 5 ? "سهرة سعيدة" : h < 12 ? "صباح الخير" : h < 17 ? "يعطيك العافية" : "مساء الخير";
  }

  var cd = document.querySelector("[data-countdown]");
  if (cd) {
    var at = new Date(cd.dataset.countdown);
    var tick = function () {
      var ms = at - new Date();
      if (isNaN(ms) || ms <= 0) { cd.hidden = true; return; }
      var d = Math.floor(ms / 864e5), hr = Math.floor(ms / 36e5) % 24, mn = Math.floor(ms / 6e4) % 60;
      cd.textContent = "باقي " + (d ? d + " يوم و " + hr + " ساعة" : hr ? hr + " ساعة و " + mn + " دقيقة" : mn + " دقيقة");
      cd.classList.toggle("is-soon", ms < 3 * 36e5);
      cd.hidden = false;
    };
    tick();
    setInterval(tick, 30000);
  }

  var io = "IntersectionObserver" in window && !reduce ? new IntersectionObserver(function (es) {
    es.forEach(function (e) {
      if (!e.isIntersecting) return;
      io.unobserve(e.target);
      e.target.classList.add("is-up");
      e.target.dispatchEvent(new CustomEvent("rise"));
    });
  }, { threshold: .1 }) : null;

  function count(el) {
    var raw = el.textContent.trim(), m = raw.match(/^(\d+)(?:([.,])(\d+))?$/);
    if (!m || reduce) return;
    var to = parseFloat(m[1] + "." + (m[3] || "0")), dec = m[3] ? m[3].length : 0, t0 = performance.now();
    (function step(now) {
      var k = Math.min(1, (now - t0) / 1200), v = to * (1 - Math.pow(1 - k, 3));
      el.textContent = dec ? v.toFixed(dec).replace(".", m[2]) : Math.round(v);
      if (k < 1) requestAnimationFrame(step); else el.textContent = raw;
    })(t0);
  }

  var RISE = "main .card, main .m-card, main .s-card, main .o-card, main .t-card, main .b-row, main .n-item, main .a-row, main .passport-card, main .d-table-wrap, main .empty-box, main .o-filters:not(.o-filters--inline), body:not(.page-home) main .strip > div";
  var STATS = ".o-card__nums b.num, .passport-card__stats .num, .kpis b.num, .team-balance__score .num";
  var order = new Map();
  document.querySelectorAll(RISE).forEach(function (el) {
    if (el.closest("[data-r], [data-split]") || (el.parentElement && el.parentElement.closest(RISE))) return;
    var nums = el.parentElement.classList.contains("strip") ? el.querySelectorAll("b.num") : el.querySelectorAll(STATS);
    var fills = el.querySelectorAll("[data-fill]");
    function go() {
      nums.forEach(count);
      fills.forEach(function (f) {
        var p = Math.min(100, 100 * (+f.dataset.fill || 0) / (+f.dataset.of || 1));
        f.classList.toggle("is-hot", p >= 75);
        requestAnimationFrame(function () { f.style.setProperty("--w", p + "%"); });
      });
    }
    if (!io) { go(); return; }
    var n = order.get(el.parentElement) || 0;
    order.set(el.parentElement, n + 1);
    el.classList.add("js-rise");
    el.style.setProperty("--rise", Math.min(n, 8) * 0.06 + "s");
    el.addEventListener("rise", go, { once: true });
    io.observe(el);
  });
})();
