/* Jersey customizer: draws the kit as SVG from one config object (the same shape kits/schema.py validates),
   keeps an undo/redo history, saves through fetch and exports PNG previews. */
(function () {
  "use strict";

  var root = document.querySelector("[data-kit-editor]");
  if (!root) return;

  var NS = "http://www.w3.org/2000/svg";
  var catalog = JSON.parse(document.getElementById("kit-catalog").textContent);
  var boot = JSON.parse(document.getElementById("kit-boot").textContent);
  var form = root.querySelector("[data-kit-form]");
  var canvas = root.querySelector("[data-canvas]");
  var fonts = {};
  catalog.fonts.forEach(function (f) { fonts[f[0]] = f[2]; });
  var densityTemplates = {};
  catalog.templates.forEach(function (t) { densityTemplates[t.id] = t.density; });

  var state = JSON.parse(document.getElementById("kit-config").textContent);
  state = merge(clone(catalog.defaults), state);
  var view = "front";
  var history = [JSON.stringify(state)];
  var cursor = 0;
  var dirty = false;
  var uid = 0;

  // Logos: shown as data URLs so exported PNGs carry them. "pending" holds files to upload on save.
  var images = { team_logo: "", sponsor_logo: "" };
  var pending = { team_logo: null, sponsor_logo: null, use_team_logo: false, remove_team_logo: false, remove_sponsor_logo: false };

  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function merge(base, extra) {
    Object.keys(extra || {}).forEach(function (k) {
      if (extra[k] && typeof extra[k] === "object" && !Array.isArray(extra[k])) base[k] = merge(base[k] || {}, extra[k]);
      else base[k] = extra[k];
    });
    return base;
  }

  // ------------------------------------------------------------------ form <-> state
  function fields() { return form.querySelectorAll("[name]:not([data-meta]):not([name=csrfmiddlewaretoken])"); }

  function writeForm() {
    fields().forEach(function (el) {
      var key = el.name, value;
      if (key.indexOf("colors.") === 0) value = state.colors[key.slice(7)];
      else value = state[key];
      if (el.type === "checkbox") el.checked = !!value;
      else if (el.type === "radio") el.checked = el.value === value;
      else if (value !== undefined && value !== null) el.value = value;
    });
    outputs();
  }

  function readForm() {
    fields().forEach(function (el) {
      var key = el.name;
      if (el.type === "radio" && !el.checked) return;
      var value = el.type === "checkbox" ? el.checked : el.value;
      if (el.type === "range") value = parseInt(value, 10);
      if (key === "number") value = String(value).replace(/\D/g, "").slice(0, 2);
      if (key.indexOf("colors.") === 0) state.colors[key.slice(7)] = value;
      else state[key] = value;
    });
  }

  function outputs() {
    form.querySelectorAll("[data-out]").forEach(function (out) {
      var v = state[out.getAttribute("data-out")];
      out.textContent = out.getAttribute("data-out") === "density" || out.getAttribute("data-out") === "number_offset" ? v : v + "%";
    });
    var d = form.querySelector("[data-density]");
    if (d) d.hidden = !densityTemplates[state.template];
  }

  // ------------------------------------------------------------------ history
  function commit() {
    var snap = JSON.stringify(state);
    if (snap === history[cursor]) return;
    history = history.slice(0, cursor + 1);
    history.push(snap);
    if (history.length > 80) history.shift();
    cursor = history.length - 1;
    dirty = true;
    buttons();
  }
  function go(step) {
    var next = cursor + step;
    if (next < 0 || next >= history.length) return;
    cursor = next;
    state = JSON.parse(history[cursor]);
    dirty = true;
    writeForm();
    render();
    buttons();
  }
  function buttons() {
    root.querySelector("[data-undo]").disabled = cursor <= 0;
    root.querySelector("[data-redo]").disabled = cursor >= history.length - 1;
  }

  // ------------------------------------------------------------------ drawing helpers
  function el(name, attrs, parent) {
    var node = document.createElementNS(NS, name);
    Object.keys(attrs || {}).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(node);
    return node;
  }
  function text(parent, value, attrs) {
    var t = el("text", attrs, parent);
    t.textContent = value;
    return t;
  }

  var BODY = "M120 52 L160 40 Q200 64 240 40 L280 52 L292 138 L290 330 Q200 342 110 330 L108 138 Z";
  var BODY_BACK = "M120 52 L160 40 Q200 50 240 40 L280 52 L292 138 L290 330 Q200 342 110 330 L108 138 Z";
  var SLEEVES = {
    short: ["M120 52 L58 94 L82 154 L110 140 Z", "M280 52 L342 94 L318 154 L290 140 Z"],
    long: ["M120 52 L56 120 L34 300 L66 306 L90 190 L110 140 Z", "M280 52 L344 120 L366 300 L334 306 L310 190 L290 140 Z"]
  };
  var CUFFS = {
    short: ["M58 94 L82 154 L74 158 L50 98 Z", "M342 94 L318 154 L326 158 L350 98 Z"],
    long: ["M34 300 L66 306 L64 318 L32 312 Z", "M366 300 L334 306 L336 318 L368 312 Z"]
  };

  function pattern(group, c) {
    var p = c.colors.pattern, n = Math.max(2, Math.min(14, c.density || 6));
    var x0 = 100, y0 = 30, w = 200, h = 320, i, s;
    switch (c.template) {
      case "vstripes":
        s = w / (n * 2);
        for (i = 0; i < n; i++) el("rect", { x: x0 + (2 * i + 1) * s, y: y0, width: s, height: h, fill: p }, group);
        break;
      case "hoops":
        s = h / (n * 2);
        for (i = 0; i < n; i++) el("rect", { x: x0, y: y0 + (2 * i + 1) * s, width: w, height: s, fill: p }, group);
        break;
      case "pinstripes":
        s = w / n;
        for (i = 1; i < n; i++) el("rect", { x: x0 + i * s - 1.5, y: y0, width: 3, height: h, fill: p }, group);
        break;
      case "gradient":
        var id = "g" + (++uid);
        var grad = el("linearGradient", { id: id, x1: 0, y1: 0, x2: 0, y2: 1 }, group);
        el("stop", { offset: "0", "stop-color": c.colors.main }, grad);
        el("stop", { offset: "1", "stop-color": p }, grad);
        el("rect", { x: x0, y: y0, width: w, height: h, fill: "url(#" + id + ")" }, group);
        break;
      case "split":
        el("rect", { x: 200, y: y0, width: 100, height: h, fill: p }, group);
        break;
      case "sash":
        el("path", { d: "M96 96 L150 30 L306 250 L306 330 Z", fill: p }, group);
        break;
      case "chevron":
        s = 26;
        var gap = h / (n + 1);
        for (i = 0; i < n; i++) {
          var y = y0 + 20 + i * gap;
          el("path", { d: "M100 " + y + " L200 " + (y + 46) + " L300 " + y + " L300 " + (y + s / 2) + " L200 " + (y + 46 + s / 2) + " L100 " + (y + s / 2) + " Z", fill: p }, group);
        }
        break;
      case "checks":
        s = w / n;
        for (var r = 0; r * s < h; r++) for (i = 0; i < n; i++) if ((r + i) % 2) el("rect", { x: x0 + i * s, y: y0 + r * s, width: s, height: s, fill: p }, group);
        break;
      case "panels":
        el("rect", { x: 100, y: 100, width: 30, height: 240, fill: p }, group);
        el("rect", { x: 270, y: 100, width: 30, height: 240, fill: p }, group);
        break;
    }
  }

  function collar(svg, c, back) {
    var col = c.colors.collar;
    if (back) {
      el("path", { d: "M160 40 Q200 52 240 40", fill: "none", stroke: col, "stroke-width": c.collar === "mandarin" ? 12 : 7, "stroke-linecap": "round" }, svg);
      return;
    }
    switch (c.collar) {
      case "vneck":
        el("path", { d: "M160 40 L200 84 L240 40", fill: "none", stroke: col, "stroke-width": 7, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
        break;
      case "polo":
        el("path", { d: "M160 40 Q200 64 240 40", fill: "none", stroke: col, "stroke-width": 7, "stroke-linecap": "round" }, svg);
        el("path", { d: "M160 40 L182 72 L200 60 Z M240 40 L218 72 L200 60 Z", fill: col }, svg);
        el("rect", { x: 195, y: 60, width: 10, height: 34, fill: col }, svg);
        break;
      case "mandarin":
        el("path", { d: "M158 38 Q200 66 242 38 L240 50 Q200 76 160 50 Z", fill: col }, svg);
        break;
      default:
        el("path", { d: "M160 40 Q200 64 240 40", fill: "none", stroke: col, "stroke-width": 7, "stroke-linecap": "round" }, svg);
    }
  }

  function styledText(svg, value, x, y, size, family, color, style, extra) {
    var base = { x: x, y: y, "font-size": size, "font-family": family, "font-weight": 800, "text-anchor": "middle", fill: color };
    Object.keys(extra || {}).forEach(function (k) { base[k] = extra[k]; });
    if (style === "shadow") {
      var sh = clone(base); sh.x = x + size * 0.05; sh.y = y + size * 0.05; sh.fill = state.colors.accent; sh.opacity = 0.75;
      text(svg, value, sh);
    }
    if (style === "outline") {
      base.fill = "none"; base.stroke = color; base["stroke-width"] = Math.max(2, size * 0.05);
    }
    return text(svg, value, base);
  }

  function logo(svg, href, cx, cy, size) {
    if (!href) return;
    el("image", { href: href, x: cx - size / 2, y: cy - size / 2, width: size, height: size, preserveAspectRatio: "xMidYMid meet" }, svg);
  }

  // Built-in crests (original shapes, no real club badge), drawn in the kit's own colours on a -1..1 grid.
  function crest(svg, kind, cx, cy, size, colors) {
    var g = el("g", { transform: "translate(" + cx + " " + cy + ") scale(" + (size / 2) + ")" }, svg);
    var edge = { stroke: colors.accent, "stroke-width": 0.12, "stroke-linejoin": "round" };
    var star = "M0 -0.42 L0.12 -0.13 L0.42 -0.13 L0.18 0.06 L0.27 0.36 L0 0.18 L-0.27 0.36 L-0.18 0.06 L-0.42 -0.13 L-0.12 -0.13 Z";
    if (kind === "shield") {
      el("path", merge({ d: "M-0.85 -0.9 L0.85 -0.9 L0.85 0.1 Q0.85 0.7 0 1 Q-0.85 0.7 -0.85 0.1 Z", fill: colors.main }, edge), g);
      el("path", { d: star, fill: colors.accent }, g);
    } else if (kind === "round") {
      el("circle", merge({ cx: 0, cy: 0, r: 0.92, fill: colors.main }, edge), g);
      el("circle", { cx: 0, cy: 0, r: 0.62, fill: "none", stroke: colors.accent, "stroke-width": 0.08 }, g);
      el("circle", { cx: 0, cy: 0, r: 0.28, fill: colors.accent }, g);
    } else if (kind === "hex") {
      el("path", merge({ d: "M0 -0.95 L0.82 -0.48 L0.82 0.48 L0 0.95 L-0.82 0.48 L-0.82 -0.48 Z", fill: colors.main }, edge), g);
      el("path", { d: "M-0.45 -0.15 L0 0.25 L0.45 -0.15 L0.45 0.12 L0 0.5 L-0.45 0.12 Z", fill: colors.accent }, g);
    } else if (kind === "falcon") {
      el("path", merge({ d: "M-0.85 -0.9 L0.85 -0.9 L0.85 0.1 Q0.85 0.7 0 1 Q-0.85 0.7 -0.85 0.1 Z", fill: colors.main }, edge), g);
      el("path", { d: "M-0.6 -0.35 Q-0.2 -0.2 0 0.15 Q0.2 -0.2 0.6 -0.35 Q0.35 0.1 0 0.55 Q-0.35 0.1 -0.6 -0.35 Z", fill: colors.accent }, g);
    } else if (kind === "crown") {
      el("circle", merge({ cx: 0, cy: 0, r: 0.92, fill: colors.main }, edge), g);
      el("path", { d: "M-0.5 0.3 L-0.55 -0.3 L-0.25 -0.05 L0 -0.42 L0.25 -0.05 L0.55 -0.3 L0.5 0.3 Z", fill: colors.accent }, g);
    }
  }

  function draw(side) {
    var c = state, back = side === "back";
    var svg = el("svg", { viewBox: "0 0 400 490", xmlns: NS, role: "img", "aria-label": back ? "الطقم من ورا" : "الطقم من قدام", "class": "kit-svg" });
    svg.setAttribute("direction", "rtl");
    var clipId = "c" + (++uid);
    var clip = el("clipPath", { id: clipId }, el("defs", {}, svg));
    el("path", { d: back ? BODY_BACK : BODY }, clip);

    // sleeves first, body over them
    SLEEVES[c.sleeve].forEach(function (d) { el("path", { d: d, fill: c.colors.sleeve, stroke: "rgba(0,0,0,.25)", "stroke-width": 1 }, svg); });
    CUFFS[c.sleeve].forEach(function (d) { el("path", { d: d, fill: c.colors.secondary }, svg); });
    el("path", { d: back ? BODY_BACK : BODY, fill: c.colors.main }, svg);
    var art = el("g", { "clip-path": "url(#" + clipId + ")" }, svg);
    pattern(art, c);
    el("path", { d: "M110 322 Q200 334 290 322 L290 330 Q200 342 110 330 Z", fill: c.colors.secondary }, svg);
    el("path", { d: back ? BODY_BACK : BODY, fill: "none", stroke: "rgba(0,0,0,.3)", "stroke-width": 1.5 }, svg);
    collar(svg, c, back);

    if (c.captain) {
      var arm = c.sleeve === "long" ? "M62 150 L94 156 L90 178 L58 172 Z" : "M70 120 L100 108 L106 126 L76 138 Z";
      el("path", { d: arm, fill: c.colors.accent }, svg);
      text(svg, "C", { x: c.sleeve === "long" ? 76 : 88, y: c.sleeve === "long" ? 172 : 130, "font-size": 15, "font-family": fonts.digits, "font-weight": 700, "text-anchor": "middle", fill: c.colors.main });
    }

    var numberFamily = fonts[c.number_font] || fonts.digits;
    var nameFamily = fonts[c.name_font] || fonts.display;
    if (!back) {
      var spot = { left: 150, right: 250, center: 200 }[c.logo_spot] || 150;
      var lsize = 34 * c.logo_size / 100;
      logo(svg, images.team_logo, spot, c.logo_spot === "center" ? 102 : 100, lsize);
      if (!images.team_logo && c.crest && c.crest !== "none") {
        crest(svg, c.crest, spot, c.logo_spot === "center" ? 102 : 100, lsize, c.colors);
      } else if (!images.team_logo && c.team_name) {
        text(svg, c.team_name.slice(0, 3), { x: spot, y: 105, "font-size": 13, "font-family": fonts.display, "font-weight": 800, "text-anchor": "middle", fill: c.colors.accent });
      }
      logo(svg, images.sponsor_logo, 200, 182, 92 * c.sponsor_size / 100);
      if (!images.sponsor_logo && c.sponsor_text) {
        text(svg, c.sponsor_text, { x: 200, y: 192, "font-size": 24 * c.sponsor_size / 100, "font-family": fonts.display, "font-weight": 800,
          "text-anchor": "middle", fill: c.colors.accent, "letter-spacing": 1,
          stroke: c.colors.main, "stroke-width": 5, "paint-order": "stroke", "stroke-linejoin": "round" });
      }
      if (c.number && c.logo_spot !== "center") {
        styledText(svg, c.number, c.logo_spot === "left" ? 250 : 150, 112, 26 * c.number_size / 100, numberFamily, c.colors.number, c.number_style);
      }
      if (c.team_name) {
        text(svg, c.team_name, { x: 200, y: 300, "font-size": 15, "font-family": fonts.display, "font-weight": 700, "text-anchor": "middle", fill: c.colors.accent, opacity: 0.9 });
      }
    } else {
      if (c.player_name) {
        styledText(svg, c.player_name, 200, 104, 26 * c.name_size / 100, nameFamily, c.colors.name, "solid", { "letter-spacing": 1 });
      }
      if (c.number) {
        var ns = 120 * c.number_size / 100;
        styledText(svg, c.number, 200, 140 + ns * 0.72 + c.number_offset, ns, numberFamily, c.colors.number, c.number_style);
      }
      if (c.team_name) {
        text(svg, c.team_name, { x: 200, y: 318, "font-size": 12, "font-family": fonts.display, "font-weight": 700, "text-anchor": "middle", fill: c.colors.accent, opacity: 0.85 });
      }
    }

    if (c.show_shorts) {
      el("path", { d: "M114 348 L286 348 L298 426 L212 426 L200 398 L188 426 L102 426 Z", fill: c.colors.shorts, stroke: "rgba(0,0,0,.3)", "stroke-width": 1.5 }, svg);
      el("path", { d: back ? "M286 348 L298 426 L290 426 L279 348 Z" : "M114 348 L102 426 L110 426 L121 348 Z", fill: c.colors.secondary }, svg);
      if (c.number && !back) {
        styledText(svg, c.number, 128, 414, 18, numberFamily, c.colors.number, "solid");
      }
    }
    if (c.show_socks) {
      [134, 236].forEach(function (x) {
        el("rect", { x: x, y: 436, width: 30, height: 48, rx: 4, fill: c.colors.socks }, svg);
        el("rect", { x: x, y: 442, width: 30, height: 6, fill: c.colors.accent }, svg);
      });
    }
    return svg;
  }

  function render() {
    canvas.innerHTML = "";
    canvas.className = "kit-canvas kit-canvas--" + view;
    if (view === "front" || view === "both") canvas.appendChild(draw("front"));
    if (view === "back" || view === "both") canvas.appendChild(draw("back"));
  }

  // ------------------------------------------------------------------ export (PNG with embedded fonts)
  var fontCss = null;
  function blobToData(blob) {
    return new Promise(function (resolve, reject) {
      var r = new FileReader();
      r.onload = function () { resolve(r.result); };
      r.onerror = reject;
      r.readAsDataURL(blob);
    });
  }
  function embeddedFonts() {
    if (fontCss !== null) return Promise.resolve(fontCss);
    var link = document.querySelector('link[href*="fonts.googleapis.com/css"]');
    if (!link) return Promise.resolve(fontCss = "");
    return fetch(link.href).then(function (r) { return r.text(); }).then(function (css) {
      var urls = css.match(/url\([^)]+\)/g) || [];
      return Promise.all(urls.map(function (u) {
        var clean = u.slice(4, -1).replace(/["']/g, "");
        return fetch(clean).then(function (r) { return r.blob(); }).then(blobToData).then(function (data) { css = css.split(clean).join(data); });
      })).then(function () { return (fontCss = css); });
    }).catch(function () { return (fontCss = ""); });
  }

  function toPng(side, scale) {
    return embeddedFonts().then(function (css) {
      var svg = draw(side);
      svg.setAttribute("width", 400 * scale);
      svg.setAttribute("height", 490 * scale);
      if (css) {
        var style = el("style", {});
        style.textContent = css;
        svg.insertBefore(style, svg.firstChild);
      }
      var source = new XMLSerializer().serializeToString(svg);
      var url = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(source);
      return new Promise(function (resolve, reject) {
        var img = new Image();
        img.onload = function () {
          var cv = document.createElement("canvas");
          cv.width = 400 * scale;
          cv.height = 490 * scale;
          cv.getContext("2d").drawImage(img, 0, 0, cv.width, cv.height);
          cv.toBlob(function (blob) { blob ? resolve(blob) : reject(new Error("png")); }, "image/png");
        };
        img.onerror = reject;
        img.src = url;
      });
    });
  }

  function download(side) {
    toPng(side, 4).then(function (blob) {
      var a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "taqseema-kit-" + side + ".png";
      document.body.appendChild(a);
      a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
    }).catch(function () { status("ما قدرنا نجهز الصورة. جرّب متصفح ثاني.", true); });
  }

  // ------------------------------------------------------------------ save
  var errorBox = root.querySelector("[data-error]");
  var statusBox = root.querySelector("[data-status]");
  function status(message, isError) {
    errorBox.hidden = !isError;
    errorBox.textContent = isError ? message : "";
    statusBox.textContent = isError ? "" : message;
  }

  function meta(name) { return form.querySelector('[name="' + name + '"]'); }

  function save() {
    var name = meta("design_name").value.trim();
    if (!name) { status("اكتب اسم للتصميم.", true); meta("design_name").focus(); return; }
    var button = root.querySelector("[data-save]");
    button.disabled = true;
    status("نحفظ…");
    Promise.all([toPng("front", 2), toPng("back", 2)]).catch(function () { return [null, null]; }).then(function (previews) {
      var data = new FormData();
      data.append("csrfmiddlewaretoken", form.querySelector("[name=csrfmiddlewaretoken]").value);
      data.append("name", name);
      data.append("team", meta("team").value);
      data.append("visibility", meta("visibility").value);
      data.append("config", JSON.stringify(state));
      if (pending.team_logo) data.append("team_logo", pending.team_logo);
      if (pending.sponsor_logo) data.append("sponsor_logo", pending.sponsor_logo);
      if (pending.use_team_logo) data.append("use_team_logo", "1");
      if (pending.remove_team_logo) data.append("remove_team_logo", "1");
      if (pending.remove_sponsor_logo) data.append("remove_sponsor_logo", "1");
      if (previews[0]) data.append("preview", previews[0], "front.png");
      if (previews[1]) data.append("preview_back", previews[1], "back.png");
      return fetch(boot.save_url, { method: "POST", body: data, headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" });
    }).then(function (r) {
      return r.json().catch(function () { return { error: "صار خطأ، جرّب مرة ثانية." }; });
    }).then(function (res) {
      button.disabled = false;
      if (res.error) { status(res.error, true); return; }
      dirty = false;
      pending = { team_logo: null, sponsor_logo: null, use_team_logo: false, remove_team_logo: false, remove_sponsor_logo: false };
      if (boot.save_url !== res.save_url) {
        boot.save_url = res.save_url;
        window.history.replaceState(null, "", res.edit_url);
      }
      statusBox.innerHTML = "";
      statusBox.append("انحفظ التصميم ✔ ");
      var link = document.createElement("a");
      link.href = res.detail_url;
      link.textContent = "افتح صفحته";
      statusBox.append(link);
      errorBox.hidden = true;
    }).catch(function () {
      button.disabled = false;
      status("ما قدرنا نحفظ. تأكد من الاتصال.", true);
    });
  }

  // ------------------------------------------------------------------ uploads
  function setImage(kind, href) {
    images[kind] = href;
    var remove = root.querySelector('[data-remove="' + kind + '"]');
    if (remove) remove.hidden = !href;
    render();
  }
  function fromUrl(kind, url) {
    if (!url) return;
    fetch(url, { credentials: "same-origin" }).then(function (r) { if (!r.ok) throw new Error(); return r.blob(); })
      .then(blobToData).then(function (data) { setImage(kind, data); }).catch(function () {});
  }

  form.querySelectorAll("[data-upload]").forEach(function (input) {
    input.addEventListener("change", function () {
      var kind = input.getAttribute("data-upload"), file = input.files[0];
      if (!file) return;
      if (file.size > 2 * 1024 * 1024) { status("الصورة أكبر من ٢ ميجا.", true); input.value = ""; return; }
      if (!/^image\/(png|jpeg|webp)$/.test(file.type)) { status("ارفع PNG أو JPG أو WEBP.", true); input.value = ""; return; }
      pending[kind] = file;
      pending["remove_" + kind] = false;
      if (kind === "team_logo") pending.use_team_logo = false;
      blobToData(file).then(function (data) { setImage(kind, data); dirty = true; status(""); });
    });
  });
  form.querySelectorAll("[data-remove]").forEach(function (button) {
    button.addEventListener("click", function () {
      var kind = button.getAttribute("data-remove");
      pending[kind] = null;
      pending["remove_" + kind] = true;
      if (kind === "team_logo") pending.use_team_logo = false;
      var input = form.querySelector('[data-upload="' + kind + '"]');
      if (input) input.value = "";
      dirty = true;
      setImage(kind, "");
    });
  });

  var teamSelect = meta("team");
  var teamRow = root.querySelector("[data-team-logo-row]");
  function teamInfo() {
    var id = parseInt(teamSelect.value, 10);
    return boot.teams.filter(function (t) { return t.id === id; })[0];
  }
  function teamChanged() {
    var t = teamInfo();
    teamRow.hidden = !(t && t.leader && t.logo);
    var vis = meta("visibility");
    vis.querySelector('[value="team"]').disabled = !t;
    if (!t) vis.value = "private";
  }
  teamSelect.addEventListener("change", function () { dirty = true; teamChanged(); });
  root.querySelector("[data-use-team-logo]").addEventListener("click", function () {
    var t = teamInfo();
    if (!t || !t.logo) return;
    pending.use_team_logo = true;
    pending.team_logo = null;
    pending.remove_team_logo = false;
    if (!state.team_name) { state.team_name = t.name.slice(0, 30); writeForm(); commit(); }
    dirty = true;
    fromUrl("team_logo", t.logo);
  });

  // ------------------------------------------------------------------ events
  form.addEventListener("input", function (e) {
    if (e.target.hasAttribute("data-meta") || e.target.hasAttribute("data-upload")) return;
    readForm();
    outputs();
    render();
  });
  form.addEventListener("change", function (e) {
    if (e.target.hasAttribute("data-meta") || e.target.hasAttribute("data-upload")) { dirty = true; return; }
    readForm();
    if (e.target.name === "number") e.target.value = state.number;
    commit();
    render();
  });
  root.querySelector("[data-undo]").addEventListener("click", function () { go(-1); });
  root.querySelector("[data-redo]").addEventListener("click", function () { go(1); });
  root.querySelector("[data-reset]").addEventListener("click", function () {
    if (!window.confirm("ترجع لإعدادات البداية؟ تقدر تتراجع بعدها.")) return;
    state = clone(catalog.defaults);
    writeForm();
    commit();
    render();
  });
  // Ready-made kits: take the preset's look, keep the team name, player name and number already typed.
  var presets = {};
  (catalog.presets || []).forEach(function (p) { presets[p.id] = p.config; });
  root.querySelectorAll("[data-preset]").forEach(function (button) {
    button.addEventListener("click", function () {
      var look = presets[button.getAttribute("data-preset")];
      if (!look) return;
      var keep = { team_name: state.team_name, player_name: state.player_name, number: state.number, captain: state.captain, kit_type: state.kit_type };
      state = merge(merge(clone(catalog.defaults), clone(look)), keep);
      if (!meta("design_name").value) meta("design_name").value = button.getAttribute("title") || "";
      root.querySelectorAll("[data-preset]").forEach(function (b) { b.classList.toggle("is-on", b === button); });
      writeForm();
      commit();
      render();
    });
  });
  root.querySelector("[data-swap]").addEventListener("click", function () {
    var a = state.colors.main;
    state.colors.main = state.colors.pattern;
    state.colors.pattern = a;
    writeForm();
    commit();
    render();
  });
  root.querySelectorAll("[data-view]").forEach(function (b) {
    b.addEventListener("click", function () {
      view = b.getAttribute("data-view");
      root.querySelectorAll("[data-view]").forEach(function (x) {
        x.classList.toggle("is-on", x === b);
        x.setAttribute("aria-pressed", x === b ? "true" : "false");
      });
      render();
    });
  });
  root.querySelectorAll("[data-export]").forEach(function (b) {
    b.addEventListener("click", function () { download(b.getAttribute("data-export")); });
  });
  root.querySelector("[data-save]").addEventListener("click", save);
  document.addEventListener("keydown", function (e) {
    if (!(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== "z") return;
    if (e.target.matches && e.target.matches("input[type=text], textarea")) return;
    e.preventDefault();
    go(e.shiftKey ? 1 : -1);
  });
  window.addEventListener("beforeunload", function (e) {
    if (!dirty) return;
    e.preventDefault();
    e.returnValue = "";
  });

  // ------------------------------------------------------------------ start
  meta("design_name").value = boot.name || "";
  if (boot.team) teamSelect.value = String(boot.team);
  meta("visibility").value = boot.visibility || "private";
  teamChanged();
  writeForm();
  render();
  buttons();
  fromUrl("team_logo", boot.files.logo);
  fromUrl("sponsor_logo", boot.files.sponsor);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(render);
})();
