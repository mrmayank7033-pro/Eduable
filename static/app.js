(function () {
  "use strict";
  var meta = document.querySelector('meta[name="csrf-token"]');
  var token = meta ? meta.content : "";

  function toast(message, kind) {
    var host = document.getElementById("toasts");
    if (!host) return;
    var el = document.createElement("div");
    el.className = "toast" + (kind === "error" ? " toast-error" : "");
    el.textContent = message; // textContent: never put server text in as HTML
    host.appendChild(el);
    setTimeout(function () { el.remove(); }, 3600);
  }

  async function api(url, body, method) {
    var res = await fetch(url, {
      method: method || "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": token },
      credentials: "same-origin",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    var data = {};
    try { data = await res.json(); } catch (e) { /* no body */ }
    if (res.status === 401) { window.location.href = document.documentElement.dataset.login || "/login"; throw new Error("Please log in again."); }
    if (!res.ok) throw new Error(data.error || "Something went wrong. Try again.");
    return data;
  }

  window.EdU = { api: api, toast: toast };

  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (e) { /* fall back */ }
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.className = "sr-only";
    document.body.appendChild(ta);
    ta.select();
    var ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    ta.remove();
    return ok;
  }

  document.addEventListener("click", async function (e) {
    var copy = e.target.closest("[data-copy]");
    if (copy) {
      var ok = await copyText(copy.dataset.copy);
      toast(ok ? "Code copied" : "Could not copy. Select the code and copy it.", ok ? "ok" : "error");
      return;
    }
    var link = e.target.closest("[data-copy-link]");
    if (link) {
      var done = await copyText(window.location.origin + link.dataset.copyLink);
      toast(done ? "Lesson link copied" : "Could not copy the link.", done ? "ok" : "error");
      return;
    }
    var act = e.target.closest("[data-action]");
    if (!act) return;
    var card = act.closest("[data-id]");
    if (!card) return;
    var id = card.dataset.id;
    act.disabled = true;
    try {
      if (act.dataset.action === "approve") {
        await api("/api/lessons/" + encodeURIComponent(id) + "/approve");
        toast("Approved");
        setTimeout(function () { window.location.reload(); }, 500);
      } else if (act.dataset.action === "remove-student") {
        if (!window.confirm("Remove this student from your class? Their reading progress is deleted. They can join again with the code.")) { act.disabled = false; return; }
        await api("/api/students/" + encodeURIComponent(id), undefined, "DELETE");
        card.remove();
        toast("Student removed");
        if (!document.querySelector("[data-student]")) window.location.reload();
      } else if (act.dataset.action === "delete") {
        if (!window.confirm("Delete this lesson? This cannot be undone.")) { act.disabled = false; return; }
        await api("/api/lessons/" + encodeURIComponent(id), undefined, "DELETE");
        card.remove();
        toast("Lesson deleted");
        if (!document.querySelector(".lesson-card")) window.location.reload();
      }
    } catch (err) {
      toast(err.message, "error");
      act.disabled = false;
    }
  });

  // Lessons page: filter tabs (supports ?filter=draft from the dashboard)
  var tabs = document.querySelectorAll("[data-filter]");
  if (tabs.length) {
    var apply = function (name) {
      var shown = 0;
      tabs.forEach(function (t) { t.setAttribute("aria-pressed", String(t.dataset.filter === name)); });
      document.querySelectorAll(".lesson-card").forEach(function (c) {
        var hide = name !== "all" && c.dataset.status !== name;
        c.hidden = hide;
        if (!hide) shown += 1;
      });
      var empty = document.getElementById("filter-empty");
      if (empty) empty.hidden = shown !== 0;
    };
    tabs.forEach(function (t) { t.addEventListener("click", function () { apply(t.dataset.filter); }); });
    var wanted = new URLSearchParams(window.location.search).get("filter");
    if (wanted === "draft" || wanted === "approved") apply(wanted);
  }
})();
