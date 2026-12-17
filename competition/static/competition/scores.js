// Score arithmetic in the browser, mirroring rules.py (spec §5): scores are thousandths,
// input has at most 2 decimals with comma or point, Total = D + E − ND and at least 0.
// The server recalculates and validates everything; this is only for live display.
window.saarScores = (function () {
  "use strict";

  const SCALE = 1000;
  const DECIMALS = 2;
  const MAX_EXECUTION = 10 * SCALE;
  const pattern = new RegExp("^\\d+(\\.\\d{1," + DECIMALS + "})?$");

  // "8,75" or "8.75" -> 8750; "" -> null; anything else -> NaN
  function parse(text) {
    const value = text.trim().replace(",", ".");
    if (value === "") return null;
    if (!pattern.test(value)) return NaN;
    const [whole, fraction = ""] = value.split(".");
    return Number(whole) * SCALE + Number(fraction.padEnd(3, "0"));
  }

  function format(thousandths) {
    return (thousandths / SCALE).toFixed(DECIMALS);
  }

  // The total as text for display, or "" while D or E is missing.
  function totalText(dText, eText, ndText) {
    const d = parse(dText);
    const e = parse(eText);
    const nd = parse(ndText) ?? 0;
    if (d === null || e === null) return "";
    if ([d, e, nd].some(Number.isNaN)) return "ungültig";
    if (e > MAX_EXECUTION) return "E > 10";
    return format(Math.max(0, d + e - nd));
  }

  return { parse, format, totalText };
})();
