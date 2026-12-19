// The "Stand" line of pages that refresh themselves (public views and organizer pages, §10):
// when the page last reached the server. After 30 s without an answer it says that the data may
// not be current, and the line sticks to the bottom of the screen, so a reader far down the page
// sees it too. Needs htmx. Organizer pages: messages ("Durchgang 2 ist beendet …") can be closed,
// and go by themselves when the active rotation changes.
(function () {
  "use strict";

  const STALE_MS = 30000;
  let lastContact = Date.now();

  function time(ms) {
    return new Date(ms).toLocaleTimeString("de-DE");
  }

  function updateFreshness() {
    const element = document.querySelector("[data-fresh]");
    if (!element || !document.getElementById("live")) return;  // the page does not refresh itself
    const stale = Date.now() - lastContact > STALE_MS;
    const text = stale
      ? `Keine Verbindung seit ${time(lastContact)} – die Anzeige ist womöglich nicht aktuell`
      : `Stand ${time(lastContact)}`;
    if (element.textContent !== text) element.textContent = text;
    element.classList.toggle("stale", stale);
    const line = element.closest(".live-status");
    if (line) line.classList.toggle("stale", stale);
  }

  document.addEventListener("htmx:afterRequest", function (event) {
    if (event.detail.successful) lastContact = Date.now();
    updateFreshness();
  });
  document.addEventListener("htmx:afterSettle", updateFreshness);
  document.addEventListener("DOMContentLoaded", updateFreshness);
  setInterval(updateFreshness, 5000);

  // --- Messages on organizer pages -------------------------------------------------
  function rotation() {
    const live = document.getElementById("live");
    return live ? live.dataset.rotation : undefined;
  }
  let shownRotation;
  document.addEventListener("DOMContentLoaded", function () {
    shownRotation = rotation();
  });
  document.addEventListener("htmx:afterSwap", function () {
    const now = rotation();
    if (now !== undefined && shownRotation !== undefined && now !== shownRotation) {
      document.querySelectorAll("main > .messages").forEach((element) => element.remove());
    }
    shownRotation = now;
  });
  document.addEventListener("click", function (event) {
    const button = event.target.closest(".messages .close-message");
    if (!button) return;
    const item = button.closest("li");
    const list = item.parentElement;
    item.remove();
    if (!list.children.length) list.remove();
  });
})();
