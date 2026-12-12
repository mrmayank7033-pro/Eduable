(function () {
  const $ = (id) => document.getElementById(id);
  const text = JSON.parse($("lesson-data").textContent);
  const reader = $("reader");
  const sentences = text.split(/(?<=[.!?])\s+/).filter(Boolean);
  const spans = [];

  sentences.forEach((s) => {
    const span = document.createElement("span");
    span.className = "s";
    span.textContent = s + " "; // textContent keeps lesson text from running as HTML
    reader.appendChild(span);
    spans.push(span);
  });

  // ---- display settings, remembered per browser (not per student) ----
  const KEY = "eduable-prefs";
  let prefs = { size: 26, contrast: false, font: "verdana", speed: "0.8" };
  try { Object.assign(prefs, JSON.parse(localStorage.getItem(KEY) || "{}")); } catch (e) {}
  function savePrefs() { try { localStorage.setItem(KEY, JSON.stringify(prefs)); } catch (e) {} }

  const FONTS = {
    verdana: "Verdana, sans-serif",
    arial: "Arial, sans-serif",
    helvetica: "Helvetica, Arial, sans-serif",
  };

  function applyPrefs() {
    reader.style.fontSize = prefs.size + "px";
    reader.style.fontFamily = FONTS[prefs.font] || FONTS.verdana;
    document.body.classList.toggle("contrast", prefs.contrast);
    $("contrast").setAttribute("aria-pressed", String(prefs.contrast));
    $("speed").value = prefs.speed;
    $("font").value = prefs.font;
  }
  applyPrefs();

  $("larger").addEventListener("click", () => { prefs.size = Math.min(prefs.size + 4, 56); applyPrefs(); savePrefs(); });
  $("smaller").addEventListener("click", () => { prefs.size = Math.max(prefs.size - 4, 16); applyPrefs(); savePrefs(); });
  $("contrast").addEventListener("click", () => { prefs.contrast = !prefs.contrast; applyPrefs(); savePrefs(); });
  $("speed").addEventListener("change", (e) => { prefs.speed = e.target.value; savePrefs(); });
  $("font").addEventListener("change", (e) => { prefs.font = e.target.value; applyPrefs(); savePrefs(); });

  // ---- reading aloud, one sentence at a time, highlighting as it goes ----
  const synth = window.speechSynthesis;
  let index = 0;
  let playing = false;

  if (!synth) {
    $("voicenote").textContent = "This browser has no built-in speech. Try Chrome or Edge.";
    ["play", "pause", "stop"].forEach((id) => ($(id).disabled = true));
  } else {
    const voices = () => synth.getVoices().filter((v) => v.lang && v.lang.toLowerCase().startsWith("en"));
    synth.onvoiceschanged = () => {
      if (!voices().length) $("voicenote").textContent = "No English voice found on this device.";
    };
  }

  function clearHighlight() { spans.forEach((s) => s.classList.remove("on")); }

  function speakFrom(i) {
    if (!synth || i >= sentences.length) { stop(); return; }
    index = i;
    clearHighlight();
    spans[i].classList.add("on");
    spans[i].scrollIntoView({ block: "center", behavior: "smooth" });
    const u = new SpeechSynthesisUtterance(sentences[i]);
    u.rate = parseFloat(prefs.speed);
    u.onend = () => { if (playing) speakFrom(i + 1); };
    u.onerror = () => { playing = false; };
    synth.speak(u);
  }

  function play() {
    if (!synth) return;
    if (synth.paused) { synth.resume(); playing = true; return; }
    synth.cancel();
    playing = true;
    speakFrom(index);
  }
  function pause() { if (synth && playing) { synth.pause(); } }
  function stop() {
    playing = false;
    index = 0;
    if (synth) synth.cancel();
    clearHighlight();
  }

  $("play").addEventListener("click", play);
  $("pause").addEventListener("click", pause);
  $("stop").addEventListener("click", stop);
  window.addEventListener("beforeunload", () => synth && synth.cancel());
})();
