// Score sheet for organizers: live total per cell, save a cell when leaving it, and
// pause the 2-second refresh while a cell has unsaved input. Needs scores.js and htmx.
(function () {
  "use strict";

  function cellOf(element) {
    return element.closest("td.cell");
  }

  function inputs(form) {
    return [form.elements.d, form.elements.e, form.elements.nd];
  }

  function updateTotal(form) {
    form.querySelector("output.total").value = window.saarScores.totalText(
      form.elements.d.value, form.elements.e.value, form.elements.nd.value
    );
  }

  function clearError(form) {
    cellOf(form).classList.remove("has-error");
    const message = form.querySelector(".cell-error");
    if (message) message.remove();
  }

  function revert(form) {
    for (const input of inputs(form)) input.value = input.dataset.original;
    cellOf(form).classList.remove("dirty");
    clearError(form);
    updateTotal(form);
  }

  // Save, unless the user cancels deleting a routine by emptying all fields.
  function save(form) {
    const cell = cellOf(form);
    const empty = inputs(form).every((input) => input.value.trim() === "");
    if (empty && cell.dataset.hasRoutine && !window.confirm("Übung löschen?")) {
      revert(form);
      return;
    }
    htmx.trigger(form, "save");
  }

  // No refresh while something is typed but not saved; also used by hx-trigger on #live.
  window.scoreSheetIdle = function () {
    return !document.querySelector("td.cell.dirty");
  };

  document.addEventListener("input", function (event) {
    const form = event.target.closest("form.score-cell");
    if (!form) return;
    cellOf(form).classList.add("dirty");
    clearError(form);
    updateTotal(form);
  });

  document.addEventListener("focusout", function (event) {
    const form = event.target.closest("form.score-cell");
    if (!form || form.contains(event.relatedTarget)) return; // still inside the cell
    const cell = cellOf(form);
    // A rejected input is not resent unchanged; it waits for a correction or Esc.
    if (cell.classList.contains("dirty") && !cell.classList.contains("has-error")) save(form);
  });

  document.addEventListener("keydown", function (event) {
    const form = event.target.closest("form.score-cell");
    if (!form) return;
    if (event.key === "Escape") revert(form);
    if (event.key === "Enter") {
      event.preventDefault();
      save(form);
    }
  });

  // A refresh that was already on its way must not overwrite input typed meanwhile.
  document.addEventListener("htmx:beforeSwap", function (event) {
    const isRefresh = event.detail.requestConfig && event.detail.requestConfig.verb === "get";
    if (isRefresh && !window.scoreSheetIdle()) event.detail.shouldSwap = false;
  });
})();
