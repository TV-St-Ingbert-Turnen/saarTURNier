// Public views. On phones, the tabs of the individual results choose which apparatus pair is
// shown (app.css hides the other columns). The choice sits on <body>, outside the part that the
// 10-second refresh replaces, and is kept for the browser tab. Also keeps the "Stand" time current.
(function () {
  "use strict";
  const KEY = "saarturnier-pair";

  function show(pair) {
    document.body.dataset.pair = pair;
  }

  try {
    const saved = sessionStorage.getItem(KEY);
    if (saved) show(saved);
  } catch (error) {
    // Storage may be blocked; the first pair is shown then.
  }

  // "Stand hh:mm:ss": when the page last reached the server. After 30 s without an answer it says
  // that the results may not be current, so stale data in a weak hall network is not taken as live.
  const STALE_MS = 30000;
  let lastContact = Date.now();

  function time(ms) {
    return new Date(ms).toLocaleTimeString("de-DE");
  }

  function updateFreshness() {
    const element = document.querySelector("[data-fresh]");
    if (!element) return;
    const stale = Date.now() - lastContact > STALE_MS;
    element.textContent = stale
      ? `Keine Verbindung seit ${time(lastContact)} – die Ergebnisse sind womöglich nicht aktuell`
      : `Stand ${time(lastContact)}`;
    element.classList.toggle("stale", stale);
  }

  document.addEventListener("htmx:afterRequest", function (event) {
    if (event.detail.successful) lastContact = Date.now();
    updateFreshness();
  });
  document.addEventListener("htmx:afterSettle", updateFreshness);
  document.addEventListener("DOMContentLoaded", updateFreshness);
  setInterval(updateFreshness, 5000);

  document.addEventListener("click", function (event) {
    const tab = event.target.closest(".pair-tabs [data-pair]");
    if (!tab) return;
    show(tab.dataset.pair);
    try {
      sessionStorage.setItem(KEY, tab.dataset.pair);
    } catch (error) {
      // Not kept; fine.
    }
  });
})();
