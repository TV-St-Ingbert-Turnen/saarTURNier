// Light or dark colours. The choice is "auto" (follow the system setting), "light" or "dark", kept in
// the browser under the same key as the admin's theme switch, so both always look the same.
// Loaded in <head> without "defer", so the page never flashes in the wrong colours.
(function () {
  "use strict";
  var KEY = "theme";
  var LABELS = { auto: "Darstellung: automatisch", light: "Darstellung: hell", dark: "Darstellung: dunkel" };
  var SHORT = { auto: "Auto", light: "Hell", dark: "Dunkel" };  // shown next to the icon on wider screens
  // Drawn icons in one stroke weight: half-filled circle, sun, moon.
  var SVG = '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" ' +
    'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">';
  var ICONS = {
    auto: SVG + '<circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor"/></svg>',
    light: SVG + '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/></svg>',
    dark: SVG + '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/></svg>',
  };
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
      buttons[i].innerHTML = ICONS[value] + '<span class="theme-label">' + SHORT[value] + "</span>";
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
