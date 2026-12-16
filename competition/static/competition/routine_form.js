// Routine form in the admin (spec §5.2): live total, and apparatus and team matching the gymnast.
// The server recalculates and validates everything; this script only helps while typing.
(function () {
  "use strict";

  const SCALE = 1000; // scores are thousandths, as on the server
  const DECIMALS = 2;

  // "8,75" or "8.75" -> 8750; "" -> null; anything else -> NaN
  function parseScore(text) {
    const value = text.trim().replace(",", ".");
    if (value === "") return null;
    const pattern = new RegExp("^\\d+(\\.\\d{1," + DECIMALS + "})?$");
    if (!pattern.test(value)) return NaN;
    const [whole, fraction = ""] = value.split(".");
    return Number(whole) * SCALE + Number(fraction.padEnd(3, "0"));
  }

  function formatScore(thousandths) {
    return (thousandths / SCALE).toFixed(DECIMALS);
  }

  function updateTotal(form) {
    const d = parseScore(form.difficulty.value);
    const e = parseScore(form.execution.value);
    const nd = parseScore(form.neutral.value) ?? 0;
    let text = "";
    if (d !== null && e !== null) {
      if ([d, e, nd].some(Number.isNaN)) text = "ungültige Eingabe";
      else if (e > 10 * SCALE) text = "E darf höchstens 10 sein";
      else text = formatScore(Math.max(0, d + e - nd));
    }
    form.total.value = text;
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
