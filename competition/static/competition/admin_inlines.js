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
    // Team members: a header row above the women and above the men, as in the results.
    document.querySelectorAll("fieldset.gender-sections").forEach(function (fieldset) {
      let previous = null;
      fieldset.querySelectorAll("tbody tr.has_original").forEach(function (row) {
        const select = row.querySelector('select[name$="-gender"]');
        if (!select || select.value === previous) return;
        previous = select.value;
        const head = document.createElement("tr");
        head.className = "gender-head";
        const cell = document.createElement("th");
        cell.colSpan = row.children.length;
        cell.textContent = select.options[select.selectedIndex].text;
        head.append(cell);
        row.before(head);
      });
    });
  });
})();
