(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var root = document.documentElement;

  // ---------- progress bars (width set here because the page's CSP blocks inline styles) ----------
  function paintBars() {
    document.querySelectorAll("[data-pct]").forEach(function (el) { el.style.width = Math.min(100, Number(el.dataset.pct) || 0) + "%"; });
  }
  paintBars();

  // ---------- display settings ----------
  var prefsNode = $("prefs-data");
  var prefs = { font: "atkinson", size: 24, line: 1.9, letter: 0.04, theme: "paper", speed: 0.8, focus: false };
  if (prefsNode) { try { Object.assign(prefs, JSON.parse(prefsNode.textContent)); } catch (e) { /* keep defaults */ } }

  var saveTimer = null;
  var pending = {};
  function save(change) {
    Object.assign(pending, change);
    clearTimeout(saveTimer);
    saveTimer = setTimeout(function () {
      var send = pending; pending = {};
      EdU.api("/api/student/prefs", send).catch(function (err) { EdU.toast(err.message, "error"); });
    }, 350);
  }

  function apply() {
    root.dataset.stheme = prefs.theme;
    root.dataset.sfont = prefs.font;
    root.style.setProperty("--size", prefs.size + "px");
    root.style.setProperty("--lh", String(prefs.line));
    root.style.setProperty("--letter", prefs.letter + "em");
    document.body.classList.toggle("focus", !!prefs.focus);
    document.querySelectorAll("[data-pref]").forEach(function (group) {
      var key = group.dataset.pref;
      group.querySelectorAll("button").forEach(function (b) {
        b.setAttribute("aria-pressed", String(String(b.dataset.value) === String(prefs[key])));
      });
    });
    document.querySelectorAll("[data-range]").forEach(function (input) {
      var key = input.dataset.range;
      input.value = prefs[key];
      var out = $(input.id + "-out");
      if (out) out.textContent = key === "size" ? prefs.size + " px" : key === "letter" ? Math.round(prefs.letter * 100) + "%" : prefs.line.toFixed(1);
    });
    document.querySelectorAll("[data-toggle]").forEach(function (box) { box.checked = !!prefs[box.dataset.toggle]; });
    var av = $("avatar");
    if (av) av.className = "avatar av-" + (prefs.avatar || 0);
  }
  apply();

  var keepInView = null; // set by the reader: after a size change, scroll back to where the student is
  function change(key, value) {
    prefs[key] = value;
    var c = {}; c[key] = value;
    apply();
    save(c);
    if (keepInView) keepInView();
  }

  document.querySelectorAll("[data-pref]").forEach(function (group) {
    group.addEventListener("click", function (e) {
      var b = e.target.closest("button");
      if (!b) return;
      var key = group.dataset.pref;
      change(key, key === "speed" || key === "avatar" ? Number(b.dataset.value) : b.dataset.value);
    });
  });
  document.querySelectorAll("[data-range]").forEach(function (input) {
    input.addEventListener("input", function () {
      var key = input.dataset.range;
      change(key, key === "size" ? parseInt(input.value, 10) : parseFloat(input.value));
    });
  });
  document.querySelectorAll("[data-toggle]").forEach(function (box) {
    box.addEventListener("change", function () { change(box.dataset.toggle, box.checked); });
  });

  // ---------- badge popup (shared by every student page) ----------
  var bdlg = $("badge-dialog");
  var queue = [];
  var showing = false;
  var afterCelebrate = null;
  function medalEl(kind, tier) {
    var node = $("medal-" + kind).content.firstElementChild.cloneNode(true);
    node.setAttribute("class", "medal tier-" + tier);
    return node;
  }
  function nextBadge() {
    var b = queue.shift();
    if (!b) {
      showing = false;
      if (afterCelebrate) { var f = afterCelebrate; afterCelebrate = null; f(); }
      return;
    }
    showing = true;
    $("badge-name").textContent = b.name;
    $("badge-blurb").textContent = b.blurb;
    var holder = $("badge-medal");
    holder.textContent = "";
    holder.appendChild(medalEl(b.kind, b.tier));
    if (bdlg.showModal) bdlg.showModal(); else bdlg.setAttribute("open", "");
  }
  function celebrate(list) {
    if (!list || !list.length) return false;
    queue.push.apply(queue, list);
    if (!showing) nextBadge();
    return true;
  }
  $("badge-close").addEventListener("click", function () { bdlg.close(); });
  bdlg.addEventListener("close", nextBadge);

  // ---------- profile: badge filter and shine ----------
  var filterBar = $("badge-filter");
  if (filterBar) {
    filterBar.addEventListener("click", function (e) {
      var b = e.target.closest("button");
      if (!b) return;
      var want = b.dataset.filter;
      filterBar.querySelectorAll("button").forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
      var any = false;
      document.querySelectorAll(".badge-grid").forEach(function (grid) {
        var shown = 0;
        grid.querySelectorAll(".bcard").forEach(function (c) {
          var hide = want !== "all" && c.dataset.state !== want;
          c.hidden = hide;
          if (!hide) shown += 1;
        });
        grid.hidden = shown === 0;
        if (grid.previousElementSibling) grid.previousElementSibling.hidden = shown === 0;
        if (shown) any = true;
      });
      $("filter-empty").hidden = any;
    });
    document.querySelectorAll("[data-shine]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var m = btn.querySelector(".bmedal");
        m.classList.remove("shine");
        void m.offsetWidth; // restart the animation
        m.classList.add("shine");
      });
    });
  }

  // ---------- reader ----------
  var lessonNode = $("lesson-data");
  var reader = $("reader");
  if (!lessonNode || !reader) return;

  var lesson = JSON.parse(lessonNode.textContent);
  var sentences = lesson.text.split(/(?<=[.!?])\s+/).filter(Boolean);
  var spans = sentences.map(function (s, i) {
    var span = document.createElement("span");
    span.className = "s";
    span.dataset.i = String(i);
    span.textContent = s + " "; // textContent: lesson text never runs as HTML
    reader.appendChild(span);
    return span;
  });
  var total = sentences.length;
  var current = lesson.done ? 0 : Math.min(Math.max((lesson.position || 1) - 1, 0), Math.max(total - 1, 0));
  var ready = false; // no progress is sent just for opening a lesson
  var done = !!lesson.done;

  function setCurrent(i, scroll) {
    current = Math.max(0, Math.min(i, total - 1));
    spans.forEach(function (s, n) { s.classList.toggle("on", n === current); });
    if (scroll) spans[current].scrollIntoView({ block: "center", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    var pct = total ? Math.round(((current + 1) / total) * 100) : 0;
    var fill = $("topbar-fill");
    fill.dataset.pct = String(done ? 100 : pct);
    paintBars();
    $("finish").hidden = current < total - 1 && !done;
    queueProgress();
  }

  var progTimer = null;
  function queueProgress() {
    if (!ready) return;
    clearTimeout(progTimer);
    progTimer = setTimeout(function () { sendProgress().then(function (d) { celebrate(d && d.badges); }); }, 1200);
  }
  function sendProgress(flag) {
    var body = { lesson_id: lesson.id, position: current + 1, total: total, done: flag === true };
    return EdU.api("/api/student/progress", body).catch(function () { return { badges: [] }; /* progress is best effort */ });
  }
  window.addEventListener("pagehide", function () {
    if (unsent > 0) {
      try {
        fetch("/api/student/heartbeat", {
          method: "POST", keepalive: true, credentials: "same-origin",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": document.querySelector('meta[name="csrf-token"]').content },
          body: JSON.stringify({ seconds: Math.min(unsent, 60) }),
        });
      } catch (e) { /* ignore */ }
    }
    if (!ready) return;
    try {
      fetch("/api/student/progress", {
        method: "POST", keepalive: true, credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": document.querySelector('meta[name="csrf-token"]').content },
        body: JSON.stringify({ lesson_id: lesson.id, position: current + 1, total: total, done: done }),
      });
    } catch (e) { /* ignore */ }
  });

  reader.addEventListener("click", function (e) {
    var s = e.target.closest(".s");
    if (!s) return;
    var i = Number(s.dataset.i);
    var wasPlaying = playing;
    setCurrent(i, false);
    if (wasPlaying) speakFrom(i);
  });

  $("mark-done").addEventListener("click", function () {
    done = true;
    clearTimeout(progTimer);
    flushBeat();
    $("mark-done").disabled = true;
    sendProgress(true).then(function (d) {
      var go = function () { window.location.href = "/student"; };
      if (celebrate((d && d.badges) || [])) { afterCelebrate = go; }
      else { EdU.toast("Well done. Lesson finished."); setTimeout(go, 900); }
    });
  });

  // ---------- learning time: counts only while the page is visible and the student is active ----------
  var lastAct = Date.now();
  ["pointerdown", "keydown", "touchstart", "scroll", "wheel"].forEach(function (ev) {
    window.addEventListener(ev, function () { lastAct = Date.now(); }, { passive: true });
  });
  var unsent = 0;
  function flushBeat() {
    if (unsent <= 0) return;
    var n = Math.min(unsent, 60);
    unsent = 0;
    EdU.api("/api/student/heartbeat", { seconds: n }).then(function (d) { celebrate(d.badges); }).catch(function () { /* best effort */ });
  }
  setInterval(function () {
    if (document.visibilityState !== "visible") return;
    if (playing || Date.now() - lastAct < 45000) unsent += 1;
    if (unsent >= 15) flushBeat();
  }, 1000);

  // ---------- reading aloud ----------
  var synth = window.speechSynthesis;
  var playing = false;
  var playBtn = $("play");

  if (!synth) {
    $("voicenote").textContent = "This browser cannot read aloud. Try Chrome or Edge.";
    ["play", "stop", "back", "next"].forEach(function (id) { $(id).disabled = true; });
  }

  function setPlayLabel() { playBtn.textContent = playing ? "Pause" : "Listen"; }

  function speakFrom(i) {
    if (!synth) return;
    synth.cancel();
    if (i >= total) { playing = false; setPlayLabel(); setCurrent(total - 1, false); $("finish").hidden = false; return; }
    setCurrent(i, true);
    var u = new SpeechSynthesisUtterance(sentences[i]);
    u.rate = Number(prefs.speed) || 0.8;
    u.lang = "en-IN";
    u.onend = function () { if (playing && current === i) speakFrom(i + 1); };
    u.onerror = function () { playing = false; setPlayLabel(); };
    synth.speak(u);
  }

  playBtn.addEventListener("click", function () {
    if (!synth) return;
    if (playing) { playing = false; synth.cancel(); setPlayLabel(); return; }
    playing = true; setPlayLabel(); speakFrom(current);
  });
  $("stop").addEventListener("click", function () { playing = false; if (synth) synth.cancel(); setPlayLabel(); });
  $("next").addEventListener("click", function () { var p = playing; setCurrent(current + 1, true); if (p) speakFrom(current); });
  $("back").addEventListener("click", function () { var p = playing; setCurrent(current - 1, true); if (p) speakFrom(current); });
  window.addEventListener("beforeunload", function () { if (synth) synth.cancel(); });

  document.addEventListener("keydown", function (e) {
    if (e.target.closest("input,select,textarea,dialog")) return;
    if (e.key === "ArrowRight") { e.preventDefault(); $("next").click(); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); $("back").click(); }
    else if (e.key === " " && !e.target.closest("button,a")) { e.preventDefault(); playBtn.click(); }
  });

  // ---------- settings sheet ----------
  var dlg = $("settings-dialog");
  $("open-settings").addEventListener("click", function () { if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", ""); });
  $("close-settings").addEventListener("click", function () { dlg.close(); });
  dlg.addEventListener("click", function (e) { if (e.target === dlg) dlg.close(); });

  keepInView = function () { requestAnimationFrame(function () { spans[current].scrollIntoView({ block: "center" }); }); };
  setCurrent(current, false);
  $("finish").hidden = !(done || current >= total - 1);
  if (current > 0) keepInView();
  ready = true;
})();
