/* Taqseema commentary recorder: records the microphone (optionally in sync with a test clip),
   previews, and uploads with progress. The server re-checks type, size, duration and consent. */
(function () {
  "use strict";

  var TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus", "audio/ogg"];
  var EXT = { "audio/webm": "webm", "audio/mp4": "m4a", "audio/ogg": "ogg" };

  function pickType() {
    if (!window.MediaRecorder || !MediaRecorder.isTypeSupported) return "";
    for (var i = 0; i < TYPES.length; i++) if (MediaRecorder.isTypeSupported(TYPES[i])) return TYPES[i];
    return "";
  }

  function csrf() {
    var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    if (m) return decodeURIComponent(m[1]);
    var input = document.querySelector("input[name=csrfmiddlewaretoken]");
    return input ? input.value : "";
  }

  function clock(seconds) {
    seconds = Math.max(0, Math.floor(seconds));
    return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
  }

  function setup(box) {
    var $ = function (sel) { return box.querySelector(sel); };
    var video = $("[data-video]"), consent = $("[data-consent]"), start = $("[data-start]"), stop = $("[data-stop]"),
        retake = $("[data-retake]"), send = $("[data-send]"), preview = $("[data-preview]"), timer = $("[data-timer]"),
        state = $("[data-state]"), error = $("[data-error]"), progress = $("[data-progress]"), title = $("[data-title]");
    var max = parseFloat(box.dataset.max) || 300;

    var supported = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);
    if (!supported) {
      $("[data-unsupported]").hidden = false;
      start.hidden = true;
      return;
    }

    var recorder = null, stream = null, chunks = [], blob = null, t0 = 0, offset = 0, duration = 0, tick = null, url = null;

    function show(el, on) { if (el) el.hidden = !on; }
    function say(text) { state.textContent = text; }
    function fail(text) { error.textContent = text; error.hidden = !text; }
    function sync() { start.disabled = !consent.checked; }
    consent.addEventListener("change", sync);
    sync();

    function release() {
      if (stream) stream.getTracks().forEach(function (t) { t.stop(); });
      stream = null;
      clearInterval(tick);
    }

    function finish() {
      if (!recorder || recorder.state === "inactive") return;
      recorder.stop();
      if (video) { video.pause(); }
    }

    start.addEventListener("click", function () {
      fail("");
      if (!consent.checked) return;
      var type = pickType();
      navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }).then(function (s) {
        stream = s;
        chunks = [];
        try {
          recorder = type ? new MediaRecorder(s, { mimeType: type }) : new MediaRecorder(s);
        } catch (e) {
          release();
          fail("ما قدرنا نبدأ التسجيل في هالمتصفح.");
          return;
        }
        recorder.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
        recorder.onstop = function () {
          duration = (performance.now() - t0) / 1000;
          release();
          var mime = (recorder.mimeType || type || "audio/webm").split(";")[0];
          blob = new Blob(chunks, { type: mime });
          if (url) URL.revokeObjectURL(url);
          url = URL.createObjectURL(blob);
          preview.src = url;
          show(preview, true); show(stop, false); show(retake, true); show(send, true);
          if (video) video.controls = true;
          say("اسمع تسجيلك، وإذا عجبك أرسله.");
        };
        offset = 0;
        recorder.start(1000);
        t0 = performance.now();
        show(start, false); show(stop, true); show(retake, false); show(send, false); show(preview, false);
        consent.disabled = true;
        say("يسجّل…");
        tick = setInterval(function () {
          var now = (performance.now() - t0) / 1000;
          timer.textContent = clock(now);
          if (now >= max) finish();
        }, 250);
        if (video) {
          video.controls = false;
          video.currentTime = 0;
          var marked = false;
          video.addEventListener("playing", function once() {
            if (marked) return;
            marked = true;
            offset = (performance.now() - t0) / 1000;  // where the clip starts inside the recording
            video.removeEventListener("playing", once);
          });
          video.onended = function () { setTimeout(finish, 1500); };
          var played = video.play();
          if (played && played.catch) played.catch(function () { fail("ما اشتغل الفيديو. اضغط تشغيل وكمّل."); video.controls = true; });
        }
      }).catch(function () {
        fail("ما سمحت للمايك. فعّل إذن المايكروفون من إعدادات المتصفح وجرّب مرة ثانية.");
      });
    });

    stop.addEventListener("click", finish);

    retake.addEventListener("click", function () {
      blob = null;
      preview.removeAttribute("src");
      show(preview, false); show(retake, false); show(send, false); show(start, true);
      consent.disabled = false;
      timer.textContent = "0:00";
      if (video) { video.currentTime = 0; }
      say("جاهز");
    });

    send.addEventListener("click", function () {
      if (!blob) return;
      fail("");
      var ext = EXT[blob.type] || "webm";
      var data = new FormData();
      data.append("audio", blob, "recording." + ext);
      data.append("consent", "1");
      data.append("offset", offset.toFixed(3));
      data.append("duration", duration.toFixed(2));
      if (box.dataset.test) data.append("test", box.dataset.test);
      if (title && title.value) data.append("title", title.value);

      var xhr = new XMLHttpRequest();
      xhr.open("POST", box.dataset.upload);
      xhr.setRequestHeader("X-CSRFToken", csrf());
      xhr.setRequestHeader("x-requested-with", "fetch");
      show(progress, true);
      send.disabled = retake.disabled = true;
      say("يرفع…");
      xhr.upload.onprogress = function (e) {
        if (e.lengthComputable) progress.style.setProperty("--w", Math.round((e.loaded / e.total) * 100) + "%");
      };
      xhr.onload = function () {
        var reply = {};
        try { reply = JSON.parse(xhr.responseText); } catch (e) { /* not JSON */ }
        if (xhr.status >= 200 && xhr.status < 300 && reply.url) {
          say("انرفع ✅");
          window.location.href = reply.url;
          return;
        }
        send.disabled = retake.disabled = false;
        show(progress, false);
        say("");
        fail(reply.error || "ما انرفع التسجيل. جرّب مرة ثانية.");
      };
      xhr.onerror = function () {
        send.disabled = retake.disabled = false;
        show(progress, false);
        fail("انقطع الاتصال. تسجيلك باقي هنا، جرّب ترسله مرة ثانية.");
      };
      xhr.send(data);
    });
  }

  document.querySelectorAll("[data-recorder]").forEach(setup);
})();
