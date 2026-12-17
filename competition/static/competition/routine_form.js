// Routine form in the admin (spec §5.2): live total, and apparatus and team matching the gymnast.
// The arithmetic is in scores.js; the server recalculates and validates everything.
(function () {
  "use strict";

  function updateTotal(form) {
    form.total.value = window.saarScores.totalText(
      form.difficulty.value, form.execution.value, form.neutral.value
    );
  }

  function updateGymnast(form) {
    const gymnast = form.gymnast;
    const option = gymnast.options[gymnast.selectedIndex];
    // The team is the label of the option group the gymnast is listed in.
    if (option && option.parentElement.tagName === "OPTGROUP") {
      form.team_info.value = option.parentElement.label;
    }
    const gymnastGenders = JSON.parse(gymnast.dataset.genders || "{}");
    const apparatusGenders = JSON.parse(form.apparatus.dataset.genders || "{}");
    const gender = gymnastGenders[gymnast.value];
    for (const choice of form.apparatus.options) {
      const hide = Boolean(gender && choice.value && apparatusGenders[choice.value] !== gender);
      choice.hidden = hide;
      choice.disabled = hide;
      if (hide && choice.selected) form.apparatus.value = "";
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    const form = document.querySelector("#routine_form");
    if (!form || !form.total) return;
    for (const name of ["difficulty", "execution", "neutral"]) {
      form[name].addEventListener("input", () => updateTotal(form));
    }
    form.gymnast.addEventListener("change", () => updateGymnast(form));
    updateTotal(form);
    updateGymnast(form);
  });
})();
