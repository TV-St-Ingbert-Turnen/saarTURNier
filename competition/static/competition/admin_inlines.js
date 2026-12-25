// Small helpers for the organizer setup pages (competition and team pages in the admin).
(function () {
  "use strict";

  document.addEventListener("click", function (event) {
    // Team rows: the pencil next to the team name reveals the name field.
    const edit = event.target.closest(".edit-name");
    if (edit) {
      const label = edit.closest(".linked-name");
      const field = label.parentElement.querySelector("input");
      label.hidden = true;
      field.hidden = false;
      field.focus();
      return;
    }
    // Judges: one field per name; "+" adds another.
    const add = event.target.closest(".add-name");
    if (add) {
      const fields = add.parentElement.querySelectorAll("input");
      const field = fields[fields.length - 1].cloneNode();
      field.value = "";
      add.before(field);
      field.focus();
    }
  });

  document.addEventListener("DOMContentLoaded", function () {
    // A name with an error must be visible right away.
    document.querySelectorAll("tr.row-form-errors + tr .linked-name").forEach(function (label) {
      label.hidden = true;
      label.parentElement.querySelector("input").hidden = false;
    });
    // Team members: a header row above the women, the men and the rows for new members.
    document.querySelectorAll("fieldset.gender-sections").forEach(function (fieldset) {
      let previous = null;
      fieldset.querySelectorAll("tbody tr.has_original").forEach(function (row) {
        const select = row.querySelector('select[name$="-gender"]');
        if (!select || select.value === previous) return;
        previous = select.value;
        insertHead(row, select.options[select.selectedIndex].text, "");
      });
      const firstNew = newRows(fieldset)[0];
      if (firstNew) insertHead(firstNew, "Neu hinzufügen", "new-head");
    });
  });

  function insertHead(row, text, extraClass) {
    const head = document.createElement("tr");
    head.className = ("gender-head " + extraClass).trim();
    const cell = document.createElement("th");
    cell.colSpan = row.children.length;
    cell.textContent = text;
    head.append(cell);
    // A row with an error has its message in the row above it; the header goes above both.
    const errors = row.previousElementSibling;
    (errors && errors.classList.contains("row-form-errors") ? errors : row).before(head);
  }

  // The rows for new members (not the hidden template that Django copies for "add another").
  function newRows(fieldset) {
    return fieldset.querySelectorAll("tbody tr.form-row:not(.has_original):not(.empty-form)");
  }

  // Team members: one empty row; once a name is typed into the last one, the next one appears.
  document.addEventListener("input", function (event) {
    const input = event.target;
    if (!input.matches('fieldset.gender-sections input[name$="-name"]') || !input.value.trim()) return;
    const fieldset = input.closest("fieldset");
    const rows = newRows(fieldset);
    if (input.closest("tr") !== rows[rows.length - 1]) return;
    const add = fieldset.querySelector("tr.add-row a");
    if (add) add.click();  // Django's own "add another", so the form count stays right
  });
})();
