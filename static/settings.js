(function () {
  "use strict";

  document.querySelectorAll("form[data-api]").forEach(function (form) {
    form.addEventListener("submit", async function (e) {
      e.preventDefault();
      var err = form.querySelector(".form-error");
      if (err) err.textContent = "";
      if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) return;
      var btn = form.querySelector("[type=submit]");
      btn.disabled = true;
      var body = {};
      new FormData(form).forEach(function (v, k) { body[k] = v; });
      try {
        await EdU.api(form.dataset.api, body);
        EdU.toast(form.dataset.done || "Saved");
        if (form.hasAttribute("data-reset")) form.reset();
        if (form.dataset.after === "login") { window.location.href = "/login"; return; }
        if (form.dataset.after === "reload") setTimeout(function () { window.location.reload(); }, 600);
      } catch (ex) {
        if (err) err.textContent = ex.message;
        EdU.toast(ex.message, "error");
      } finally {
        btn.disabled = false;
      }
    });
  });

  document.querySelectorAll('input[name="theme"]').forEach(function (radio) {
    radio.addEventListener("change", async function () {
      document.documentElement.dataset.theme = radio.value;
      try {
        await EdU.api("/api/settings/appearance", { theme: radio.value });
        EdU.toast("Appearance saved");
      } catch (ex) {
        EdU.toast(ex.message, "error");
      }
    });
  });

  var regen = document.getElementById("regen");
  if (regen) {
    regen.addEventListener("click", async function () {
      if (!window.confirm("Make a new class code? The old code stops working straight away.")) return;
      regen.disabled = true;
      try {
        var d = await EdU.api("/api/settings/code/regenerate");
        document.querySelectorAll("[data-code]").forEach(function (n) { n.textContent = d.code; });
        document.querySelectorAll("[data-copy]").forEach(function (b) { b.dataset.copy = d.code; });
        EdU.toast("New code ready. The old one no longer works.");
      } catch (ex) {
        EdU.toast(ex.message, "error");
      } finally {
        regen.disabled = false;
      }
    });
  }
})();
