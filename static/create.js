(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  if (!$("adapt")) return;

  var SAMPLE_TITLE = "Water and plants";
  var SAMPLE_TEXT =
    "The sun heats the oceans every single day, and the warm water rises into the sky as vapour. " +
    "Photosynthesis is the process by which green plants convert light energy into chemical energy. " +
    "Plants obtain water through their roots.";

  function setStep(n) {
    document.querySelectorAll("[data-step]").forEach(function (el) {
      var s = Number(el.dataset.step);
      el.classList.toggle("is-active", s === n);
      el.classList.toggle("is-done", s < n);
      if (s === n) el.setAttribute("aria-current", "step"); else el.removeAttribute("aria-current");
    });
  }

  $("sample").addEventListener("click", function () {
    if (!$("title").value.trim()) $("title").value = SAMPLE_TITLE;
    $("text").value = SAMPLE_TEXT;
    $("text").focus();
  });

  $("adapt").addEventListener("click", async function () {
    $("error").textContent = "";
    var text = $("text").value.trim();
    if (!text) { $("error").textContent = "Paste some lesson text first."; $("text").focus(); return; }
    $("adapt").disabled = true;
    try {
      var r = await EdU.api("/api/adapt", { text: text, grade: $("grade").value, need: $("need").value });
      $("orig").textContent = text;
      $("simplified").value = r.simplified;
      $("f-engine").textContent = r.engine;
      $("f-time").textContent = r.latency_ms + " ms";
      $("f-grade").textContent = "from " + r.grade_before + " to " + r.grade_after + " (aim for " + r.target_grade + ")";
      var list = $("flags");
      list.textContent = "";
      r.flags.forEach(function (f) {
        var li = document.createElement("li");
        li.textContent = f.reason;
        list.appendChild(li);
      });
      $("flagbox").hidden = r.flags.length === 0;
      $("checked").checked = false;
      $("approve").disabled = true;
      $("review").hidden = false;
      setStep(2);
      $("review").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (err) {
      $("error").textContent = err.message;
      EdU.toast(err.message, "error");
    } finally {
      $("adapt").disabled = false;
    }
  });

  $("checked").addEventListener("change", function () {
    $("approve").disabled = !$("checked").checked;
    setStep($("checked").checked ? 3 : 2);
  });

  async function save(approved) {
    $("error").textContent = "";
    try {
      await EdU.api("/api/lessons", {
        title: $("title").value,
        text: $("simplified").value,
        grade: $("grade").value,
        need: $("need").value,
        approved: approved,
      });
      EdU.toast(approved ? "Approved. Students in your class can now open it." : "Saved as a draft");
      setTimeout(function () { window.location.href = "/lessons"; }, 700);
    } catch (err) {
      EdU.toast(err.message, "error");
      $("error").textContent = err.message;
      $("title").focus();
    }
  }
  $("draft").addEventListener("click", function () { save(false); });
  $("approve").addEventListener("click", function () { save(true); });

  $("listen").addEventListener("click", function () {
    if (!("speechSynthesis" in window)) { EdU.toast("This browser has no built-in speech. Try Chrome or Edge.", "error"); return; }
    window.speechSynthesis.cancel();
    var u = new SpeechSynthesisUtterance($("simplified").value);
    u.rate = 0.9;
    window.speechSynthesis.speak(u);
  });
  $("stop").addEventListener("click", function () { if (window.speechSynthesis) window.speechSynthesis.cancel(); });
})();
