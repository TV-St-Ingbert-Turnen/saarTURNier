// Judges panel tablet (spec §2.2, §10): entry dialog, offline queue and connection status.
//
// Every score goes into a queue in localStorage first and is sent from there, oldest
// first, retrying until the server answers. The server treats each submission as
// "this is the score of this gymnast on this apparatus", so a submission that arrives
// twice changes nothing. Submissions the server rejects (e.g. the apparatus was closed
// meanwhile) are kept in a list of rejected scores for the judges to see.
// Needs scores.js and htmx.
(function () {
  "use strict";

  const body = document.body;
  const QUEUE_KEY = body.dataset.queueKey;
  const FAILED_KEY = QUEUE_KEY + "-failed";
  const SUBMIT_URL = body.dataset.submitUrl;
  const CSRF = body.dataset.csrf;
  const LOGIN_URL = body.dataset.loginUrl;
  const WARN_AFTER_MS = 10000;
  const RETRY_MS = 3000;

  let lastContact = Date.now();
  let sending = false;
  let loggedOut = false;

  // --- Storage ----------------------------------------------------------------

  function load(key) {
    try {
      return JSON.parse(localStorage.getItem(key) || "[]");
    } catch (error) {
      return [];
    }
  }

  function store(key, items) {
    localStorage.setItem(key, JSON.stringify(items));
  }

  // crypto.randomUUID needs HTTPS; getRandomValues also works on a plain local network.
  function uuid4() {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
    return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
  }

  // --- Sending ------------------------------------------------------------------

  function enqueue(item) {
    const queue = load(QUEUE_KEY);
    queue.push(item);
    store(QUEUE_KEY, queue);
    render();
    send();
  }

  async function send() {
    if (sending || loggedOut) return;
    sending = true;
    try {
      for (;;) {
        const queue = load(QUEUE_KEY);
        if (queue.length === 0) break;
        const item = queue[0];
        let response;
        try {
          response = await fetch(SUBMIT_URL, {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json", "X-CSRFToken": CSRF },
            body: JSON.stringify(item),
          });
        } catch (error) {
          break; // offline: keep the queue and try again later
        }
        if (response.status === 401 || response.status === 403) {
          loggedOut = true; // logged out or new password: keep the queue for after the new login
          break;
        }
        if (response.status >= 500) break; // server trouble: try again later
        lastContact = Date.now();
        if (!response.ok) {
          let message = "Nicht gespeichert.";
          try {
            message = (await response.json()).error || message;
          } catch (error) { /* keep the default message */ }
          const failed = load(FAILED_KEY);
          failed.push(Object.assign({}, item, { error: message }));
          store(FAILED_KEY, failed);
        }
        const rest = load(QUEUE_KEY);
        rest.shift();
        store(QUEUE_KEY, rest);
        render();
      }
    } finally {
      sending = false;
      render();
    }
  }

  // --- Display ------------------------------------------------------------------

  function describe(item) {
    const what = item.op === "delete" ? "löschen" : `D ${item.d} · E ${item.e} · ND ${item.nd || "0"}`;
    return `${item.name} (${item.team}): ${what}`;
  }

  function render() {
    const queue = load(QUEUE_KEY);
    const failed = load(FAILED_KEY);
    const outbox = document.getElementById("outbox");
    if (outbox) {
      outbox.hidden = queue.length === 0 && failed.length === 0;
      outbox.replaceChildren();
      if (queue.length) {
        const title = document.createElement("h2");
        title.textContent = `Noch nicht gesendet (${queue.length})`;
        const list = document.createElement("ul");
        for (const item of queue) {
          const li = document.createElement("li");
          li.textContent = describe(item);
          list.append(li);
        }
        outbox.append(title, list);
      }
      if (failed.length) {
        const title = document.createElement("h2");
        title.className = "error-title";
        title.textContent = "Nicht gespeichert – bitte prüfen oder die Wettkampfleitung informieren";
        const list = document.createElement("ul");
        failed.forEach((item, index) => {
          const li = document.createElement("li");
          li.textContent = `${describe(item)} – ${item.error} `;
          const dismiss = document.createElement("button");
          dismiss.type = "button";
          dismiss.className = "small";
          dismiss.textContent = "Ausblenden";
          dismiss.addEventListener("click", () => {
            const rest = load(FAILED_KEY);
            rest.splice(index, 1);
            store(FAILED_KEY, rest);
            render();
          });
          li.append(dismiss);
          list.append(li);
        });
        outbox.append(title, list);
      }
    }

    // Show scores that are still on their way on the gymnast buttons.
    const pending = new Map(queue.map((item) => [item.gymnast + ":" + item.apparatus, item]));
    const live = document.getElementById("live");
    for (const button of document.querySelectorAll("button.gymnast")) {
      const item = pending.get(button.dataset.gymnast + ":" + (live && live.dataset.apparatus));
      button.classList.toggle("pending", Boolean(item));
      if (item) {
        button.querySelector(".score").textContent =
          item.op === "delete" ? "wird gelöscht" : window.saarScores.totalText(item.d, item.e, item.nd);
      }
    }
    const complete = document.querySelector("#complete-form button");
    if (complete) complete.disabled = queue.length > 0;
    updateConnection();
  }

  function updateConnection() {
    const element = document.getElementById("connection");
    if (!element) return;
    const pending = load(QUEUE_KEY).length;
    const seconds = Math.round((Date.now() - lastContact) / 1000);
    element.className = "connection";
    if (loggedOut) {
      element.classList.add("bad");
      element.innerHTML = "";
      const link = document.createElement("a");
      link.href = LOGIN_URL + "?next=" + encodeURIComponent(location.pathname);
      link.textContent = "Abgemeldet – bitte neu anmelden";
      element.append(link);
    } else if (Date.now() - lastContact > WARN_AFTER_MS) {
      element.classList.add("bad");
      element.textContent = `Keine Verbindung seit ${seconds} s` + (pending ? ` · ${pending} nicht gesendet` : "");
    } else {
      element.classList.add(pending ? "busy" : "ok");
      element.textContent = pending ? `Verbunden · sende ${pending}` : "Verbunden";
    }
  }

  // --- Entry dialog ---------------------------------------------------------------

  const dialog = document.getElementById("entry");
  const form = document.getElementById("entry-form");

  function fields() {
    return { d: form.elements.d, e: form.elements.e, nd: form.elements.nd };
  }

  function updateTotal() {
    const f = fields();
    document.getElementById("entry-total").value =
      window.saarScores.totalText(f.d.value, f.e.value, f.nd.value) || "–";
  }

  function openEntry(button) {
    const live = document.getElementById("live");
    const queued = load(QUEUE_KEY).filter(
      (item) => item.gymnast === button.dataset.gymnast && item.apparatus === live.dataset.apparatus
    ).pop();
    const source = queued && queued.op === "save" ? queued : button.dataset;
    const exists = Boolean(button.dataset.routine) || (queued && queued.op === "save");
    dialog.dataset.gymnast = button.dataset.gymnast;
    dialog.dataset.name = button.dataset.name;
    dialog.dataset.team = button.dataset.team;
    dialog.dataset.apparatus = live.dataset.apparatus;
    dialog.dataset.rotation = live.dataset.rotation;
    dialog.dataset.id = button.dataset.routine || (queued && queued.id) || uuid4();
    document.getElementById("entry-name").textContent = button.dataset.name;
    document.getElementById("entry-team").textContent = button.dataset.team;
    document.getElementById("entry-error").textContent = "";
    document.getElementById("entry-delete").hidden = !exists;
    const f = fields();
    f.d.value = source.d || "";
    f.e.value = source.e || "";
    f.nd.value = source.nd && source.nd !== "0.00" ? source.nd : "";
    updateTotal();
    dialog.showModal();
    f.d.focus();
  }

  function submission(op) {
    const f = fields();
    return {
      op: op,
      id: dialog.dataset.id,
      gymnast: dialog.dataset.gymnast,
      apparatus: dialog.dataset.apparatus,
      rotation: dialog.dataset.rotation,
      d: f.d.value.trim(),
      e: f.e.value.trim(),
      nd: f.nd.value.trim(),
      name: dialog.dataset.name,
      team: dialog.dataset.team,
    };
  }

  function check(item) {
    const parse = window.saarScores.parse;
    if (!item.d || !item.e) return "Bitte D und E eingeben.";
    if ([item.d, item.e, item.nd].some((value) => Number.isNaN(parse(value)))) {
      return "Bitte Zahlen mit höchstens 2 Nachkommastellen eingeben.";
    }
    if (parse(item.e) > 10000) return "E darf höchstens 10 sein.";
    return "";
  }

  if (form) {
    form.addEventListener("input", updateTotal);
    // Enter (the keyboard's "Weiter") moves on from D to E to ND; only Enter in ND saves, so a
    // half-changed score is never saved by accident.
    form.addEventListener("keydown", function (event) {
      if (event.key !== "Enter" || event.isComposing) return;
      const next = { d: "e", e: "nd" }[event.target.name];
      if (!next) return;
      event.preventDefault();
      form.elements[next].focus();
      form.elements[next].select();
    });
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      const item = submission("save");
      const problem = check(item);
      if (problem) {
        document.getElementById("entry-error").textContent = problem;
        return;
      }
      dialog.close();
      enqueue(item);
    });
    document.getElementById("entry-delete").addEventListener("click", function () {
      if (!window.confirm(`Übung von ${dialog.dataset.name} löschen?`)) return;
      dialog.close();
      enqueue(submission("delete"));
    });
    document.getElementById("entry-cancel").addEventListener("click", () => dialog.close());
  }

  document.addEventListener("click", function (event) {
    const button = event.target.closest("button.gymnast");
    if (button && !button.disabled) openEntry(button);
  });

  // J1: the total number of routines, so that a forgotten gymnast is noticed before completing.
  function completeQuestion(data) {
    const count = Number(data.routines || 0);
    const routines = count === 1 ? "1 Übung" : `${count} Übungen`;
    return `${data.label || "Gerät"} abschließen? In diesem Durchgang sind ${routines} gewertet. ` +
      "Danach kann nur noch die Wettkampfleitung Wertungen ändern.";
  }

  document.addEventListener("submit", function (event) {
    if (event.target.id !== "complete-form") return;
    if (load(QUEUE_KEY).length > 0) {
      event.preventDefault();
      window.alert("Es sind noch Wertungen nicht gesendet. Bitte warten, bis die Verbindung wieder steht.");
    } else if (!window.confirm(completeQuestion(event.target.dataset))) {
      event.preventDefault();
    }
  });

  // --- Refresh and connection -------------------------------------------------------

  // No swap while the entry dialog is open (the poll itself still runs).
  window.tabletIdle = function () {
    return !(dialog && dialog.open);
  };

  document.addEventListener("htmx:beforeSwap", function (event) {
    if (!window.tabletIdle()) event.detail.shouldSwap = false;
  });
  document.addEventListener("htmx:afterRequest", function (event) {
    const status = event.detail.xhr ? event.detail.xhr.status : 0;
    if (event.detail.successful) {
      lastContact = Date.now();
      loggedOut = false;
    } else if (status === 401) {
      loggedOut = true;
    }
    updateConnection();
  });
  document.addEventListener("htmx:afterSwap", render);

  window.addEventListener("online", send);
  setInterval(send, RETRY_MS);
  setInterval(updateConnection, 1000);
  document.addEventListener("DOMContentLoaded", function () {
    render();
    send();
  });

  // For tests in a browser without a server.
  // unsent(): reported with every refresh, so that organizers see waiting scores (§10).
  window.saarTablet = {
    enqueue, send, render, uuid4, completeQuestion, queueKey: QUEUE_KEY,
    unsent: function () { return load(QUEUE_KEY).length; },
  };
})();
