// Public views. On phones, the tabs of the individual results choose which apparatus pair is
// shown (app.css hides the other columns). The choice sits on <body>, outside the part that the
// 10-second refresh replaces, and is kept for the browser tab. The "Stand" line: live_status.js.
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
