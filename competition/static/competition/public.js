// Public views. On phones, the tabs of the individual results choose which apparatus pair is
// shown (app.css hides the other columns). The choice sits on <body>, outside the part that the
// 10-second refresh replaces, and is kept for the browser tab. The "Stand" line: live_status.js.
(function () {
  "use strict";
  const KEY = "saarturnier-pair";

  // The chosen tab is pressed, also for screen readers; the tabs are inside the refreshed part.
  function show(pair) {
    document.body.dataset.pair = pair;
    for (const tab of document.querySelectorAll(".pair-tabs [data-pair]")) {
      tab.setAttribute("aria-pressed", String(tab.dataset.pair === pair));
    }
  }

  try {
    const saved = sessionStorage.getItem(KEY);
    if (saved) show(saved);
  } catch (error) {
    // Storage may be blocked; the first pair is shown then.
  }

  document.addEventListener("DOMContentLoaded", () => show(document.body.dataset.pair));
  document.addEventListener("htmx:afterSettle", () => show(document.body.dataset.pair));

  // The tabs, and the links in "noch nicht geturnt · Ergebnisse: Sprung", which stay at their team.
  document.addEventListener("click", function (event) {
    const tab = event.target.closest(".pair-tabs [data-pair], .pair-link[data-pair]");
    if (!tab) return;
    show(tab.dataset.pair);
    const team = tab.closest(".team-sheet");
    if (team) team.scrollIntoView({ block: "start" });
    try {
      sessionStorage.setItem(KEY, tab.dataset.pair);
    } catch (error) {
      // Not kept; fine.
    }
  });
})();
