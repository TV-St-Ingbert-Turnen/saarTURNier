// Light or dark colours. The choice is "auto" (follow the system setting), "light" or "dark", kept in
// the browser under the same key as the admin's theme switch, so both always look the same.
// Loaded in <head> without "defer", so the page never flashes in the wrong colours.
(function () {
  "use strict";
  var KEY = "theme";
  var LABELS = { auto: "Darstellung: automatisch", light: "Darstellung: hell", dark: "Darstellung: dunkel" };
  var ICONS = { auto: "◐", light: "☀", dark: "☾" };
  var systemDark = window.matchMedia("(prefers-color-scheme: dark)");

  function choice() {
    var value = null;
    try { value = localStorage.getItem(KEY); } catch (error) { /* storage blocked: follow the system */ }
    return LABELS[value] ? value : "auto";
  }

  function apply() {
    var value = choice();
    var dark = value === "dark" || (value === "auto" && systemDark.matches);
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    var buttons = document.querySelectorAll(".theme-toggle");
    for (var i = 0; i < buttons.length; i++) {
      buttons[i].textContent = ICONS[value];
      buttons[i].title = LABELS[value];
      buttons[i].setAttribute("aria-label", LABELS[value] + " (wechseln)");
    }
  }

  // Like the admin: every click changes how the page looks (auto, then the opposite of the system, then the same).
  function next(value) {
    if (systemDark.matches) return { auto: "light", light: "dark", dark: "auto" }[value];
    return { auto: "dark", dark: "light", light: "auto" }[value];
  }

  apply();
  document.addEventListener("DOMContentLoaded", apply);
  systemDark.addEventListener("change", apply);
  window.addEventListener("storage", apply); // changed in another tab or in the admin
  document.addEventListener("click", function (event) {
    if (!event.target.closest || !event.target.closest(".theme-toggle")) return;
    try { localStorage.setItem(KEY, next(choice())); } catch (error) { return; }
    apply();
  });
})();
