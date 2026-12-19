// Score sheet for organizers: live total per cell, save a cell when leaving it, and
// pause the 2-second refresh while a cell has unsaved input. A saved cell lights up briefly
// and the page refreshes at once, so counting marks and totals follow. Editing a published
// score says that the change is public at once. Needs scores.js and htmx.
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
    const note = form.querySelector(".cell-note");
    if (note) note.remove();
    updateTotal(form);
  }

  // Save, unless the user cancels deleting a routine by emptying all fields.
  function save(form) {
    const cell = cellOf(form);
    const empty = inputs(form).every((input) => input.value.trim() === "");
    if (empty && cell.dataset.hasRoutine) {
      const question = `Übung von ${cell.dataset.label} löschen?` +
        (cell.dataset.published ? " Sie ist veröffentlicht; die öffentlichen Ergebnisse ändern sich sofort." : "");
      if (!window.confirm(question)) {
        revert(form);
        return;
      }
    }
    htmx.trigger(form, "save");
  }

  // A published score that is changed shows up in the public views at once (§7.2): say so.
  function notePublished(form) {
    const cell = cellOf(form);
    if (!cell.dataset.published || form.querySelector(".cell-note")) return;
    const note = document.createElement("p");
    note.className = "cell-note";
    note.textContent = "Veröffentlicht: Änderung ist sofort öffentlich.";
    form.append(note);
  }

  // "Gespeichert": the cell lights up for a moment. The refresh right after replaces the cell,
  // so the animation goes on in the new one where it was.
  const FLASH_MS = 1600;
  let flash = null;

  function showFlash() {
    if (!flash) return;
    const elapsed = Date.now() - flash.start;
    const cell = document.getElementById(flash.id);
    if (elapsed >= FLASH_MS) {
      flash = null;
      return;
    }
    if (cell && !cell.classList.contains("has-error")) {
      cell.style.animationDelay = `-${elapsed}ms`;
      cell.classList.add("saved");
    }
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
    notePublished(form);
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

  // A saved cell: its response replaces the form's cell, so htmx's later events fire on a form
  // that is no longer in the page. Take note before the swap, light the new cell up after it.
  document.addEventListener("htmx:beforeSwap", function (event) {
    const isSave = event.detail.requestConfig && event.detail.requestConfig.verb === "post";
    const cell = isSave && cellOf(event.detail.elt);
    if (!cell || !event.detail.shouldSwap || event.detail.xhr.responseText.includes("has-error")) return;
    flash = { id: cell.id, start: Date.now() };
    requestAnimationFrame(function () {
      showFlash();
      const live = document.getElementById("live");
      if (live) htmx.trigger(live, "refresh");  // counting marks and totals follow at once
    });
  });
  document.addEventListener("htmx:afterSwap", showFlash);

  // A refresh that was already on its way must not overwrite input typed meanwhile.
  document.addEventListener("htmx:beforeSwap", function (event) {
    const isRefresh = event.detail.requestConfig && event.detail.requestConfig.verb === "get";
    if (isRefresh && !window.scoreSheetIdle()) event.detail.shouldSwap = false;
  });
})();
