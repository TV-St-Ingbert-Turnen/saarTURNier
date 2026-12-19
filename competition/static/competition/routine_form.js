// Routine form in the admin (spec §5.2): live total, apparatus and team matching the gymnast, and
// how many routines the team already has on the chosen apparatus (limit §4.2).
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

  // "TV A: 2 von 3 Übungen am Boden (weiblich)", next to the apparatus, before saving.
  function updateLimit(form) {
    let hint = document.getElementById("routine-limit");
    if (!hint) {
      hint = document.createElement("div");
      hint.id = "routine-limit";
      hint.className = "help";
      form.apparatus.insertAdjacentElement("afterend", hint);
    }
    const teams = JSON.parse(form.gymnast.dataset.teams || "{}");
    const counts = JSON.parse(form.apparatus.dataset.counts || "{}");
    const team = teams[form.gymnast.value];
    const apparatus = form.apparatus.value;
    if (!team || !apparatus) {
      hint.textContent = "";
      return;
    }
    const key = team[0] + ":" + apparatus;
    const max = Number(form.apparatus.dataset.max || 3);
    const count = counts[key] || 0;
    const own = form.apparatus.dataset.own === key;  // the routine being edited is already counted
    const label = form.apparatus.options[form.apparatus.selectedIndex].text;
    hint.textContent = `${team[1]}: ${count} von ${max} Übungen am ${label}` +
      (count >= max && !own ? " – das Limit ist erreicht." : "");
    hint.classList.toggle("errornote-inline", count >= max && !own);
  }

  document.addEventListener("DOMContentLoaded", function () {
    const form = document.querySelector("#routine_form");
    if (!form || !form.total) return;
    for (const name of ["difficulty", "execution", "neutral"]) {
      form[name].addEventListener("input", () => updateTotal(form));
    }
    form.gymnast.addEventListener("change", () => { updateGymnast(form); updateLimit(form); });
    form.apparatus.addEventListener("change", () => updateLimit(form));
    updateTotal(form);
    updateGymnast(form);
    updateLimit(form);
  });
})();
