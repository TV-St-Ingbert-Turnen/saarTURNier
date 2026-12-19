// Judges panel tablet (spec §2.2, §10): entry dialog, offline queue and connection status.
//
// Every score goes into a queue in localStorage first and is sent from there, oldest
// first, retrying until the server answers. The server treats each submission as
// "this is the score of this gymnast on this apparatus", so a submission that arrives
// twice changes nothing. Submissions the server rejects (e.g. the apparatus was closed
// meanwhile) are kept in a list of rejected scores for the judges to see, and their
// tiles are marked; tapping such a tile opens the rejected values again.
// Scores are shown with a decimal comma, as judges type them; both are accepted.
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
  let skippedSwap = false;  // a refresh arrived while the entry dialog was open

  function comma(text) {
    return String(text ?? "").replace(".", ",");
  }

  function sameScore(a, b) {
    return a.gymnast === b.gymnast && a.apparatus === b.apparatus;
  }

  function refreshNow() {
    const live = document.getElementById("live");
    if (live && window.htmx) window.htmx.trigger(live, "refresh");
  }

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

  // Show a score the server accepted on its tile at once; the refresh that follows brings
  // the rest (team count, the limit), but may be held back while the entry dialog is open.
  function showSaved(item, data) {
    const live = document.getElementById("live");
    const button = document.getElementById("gymnast-" + item.gymnast);
    if (!button || !live || live.dataset.apparatus !== item.apparatus) return;
    const score = button.querySelector(".score");
    if (item.op === "delete") {
      Object.assign(button.dataset, { routine: "", d: "", e: "", nd: "" });
      button.classList.remove("scored");
      score.textContent = "–";
    } else {
      Object.assign(button.dataset, { routine: data.id || item.id, d: comma(item.d), e: comma(item.e), nd: comma(item.nd) });
      button.classList.add("scored");
      score.textContent = comma(data.total);
    }
  }

  async function send() {
    if (sending || loggedOut) return;
    sending = true;
    let sent = false;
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
        let data = {};
        try {
          data = await response.json();
        } catch (error) { /* no details */ }
        if (response.ok) {
          showSaved(item, data);
        } else {
          const failed = load(FAILED_KEY);
          failed.push(Object.assign({}, item, { error: data.error || "Nicht gespeichert." }));
          store(FAILED_KEY, failed);
        }
        sent = true;
        const rest = load(QUEUE_KEY);
        rest.shift();
        store(QUEUE_KEY, rest);
        render();
      }
    } finally {
      sending = false;
      render();
      if (sent && load(QUEUE_KEY).length === 0) refreshNow();
    }
  }

  // --- Display ------------------------------------------------------------------

  function describe(item) {
    const what = item.op === "delete" ? "löschen" : `D ${comma(item.d || "0")} · E ${comma(item.e || "0")} · ND ${comma(item.nd || "0")}`;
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

    // Show scores that are still on their way, and rejected ones, on the gymnast buttons.
    const key = (item) => item.gymnast + ":" + item.apparatus;
    const pending = new Map(queue.map((item) => [key(item), item]));
    const rejected = new Map(failed.map((item) => [key(item), item]));
    const live = document.getElementById("live");
    for (const button of document.querySelectorAll("button.gymnast")) {
      const id = button.dataset.gymnast + ":" + (live && live.dataset.apparatus);
      const item = pending.get(id);
      const refused = !item && rejected.get(id);
      button.classList.toggle("pending", Boolean(item));
      button.classList.toggle("rejected", Boolean(refused));
      if (item) {
        button.querySelector(".score").textContent =
          item.op === "delete" ? "wird gelöscht" : comma(window.saarScores.totalText(item.d, item.e, item.nd));
      } else if (refused) {
        button.querySelector(".score").textContent = "abgelehnt";
      }
    }
    const complete = document.getElementById("complete-button");
    if (complete) complete.disabled = queue.length > 0;
    const blocked = document.getElementById("complete-blocked");
    if (blocked) blocked.hidden = queue.length === 0;
    updateConnection();
  }

  // The pill changes every second while offline. Screen readers hear only when the state
  // changes, from a hidden status line, not every second.
  const ANNOUNCE = {
    offline: "Keine Verbindung. Die Wertungen bleiben auf dem Tablet und werden später gesendet.",
    online: "Verbindung wieder da.",
    loggedOut: "Abgemeldet. Bitte neu anmelden.",
  };
  let announced = "online";

  function announce(state) {
    if (state === announced) return;
    announced = state;
    const element = document.getElementById("connection-announce");
    if (element) element.textContent = ANNOUNCE[state];
  }

  function updateConnection() {
    const element = document.getElementById("connection");
    if (!element) return;
    const pending = load(QUEUE_KEY).length;
    const seconds = Math.round((Date.now() - lastContact) / 1000);
    element.className = "connection";
    if (loggedOut) {
      element.classList.add("bad");
      if (!element.querySelector("a")) {  // keep the link (and its focus) while nothing changes
        const link = document.createElement("a");
        link.href = LOGIN_URL + "?next=" + encodeURIComponent(location.pathname);
        link.textContent = "Abgemeldet – bitte neu anmelden";
        element.replaceChildren(link);
      }
      announce("loggedOut");
    } else if (Date.now() - lastContact > WARN_AFTER_MS) {
      element.classList.add("bad");
      element.textContent = `Keine Verbindung seit ${seconds} s` + (pending ? ` · ${pending} nicht gesendet` : "");
      announce("offline");
    } else {
      element.classList.add(pending ? "busy" : "ok");
      element.textContent = pending ? `Verbunden · sende ${pending}` : "Verbunden";
      announce("online");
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
      comma(window.saarScores.totalText(f.d.value, f.e.value, f.nd.value)) || "–";
  }

  function openEntry(button) {
    const live = document.getElementById("live");
    const target = { gymnast: button.dataset.gymnast, apparatus: live.dataset.apparatus };
    const queued = load(QUEUE_KEY).filter((item) => sameScore(item, target)).pop();
    // A rejected score opens with its values, so the judges can check and send it again.
    const refused = !queued && load(FAILED_KEY).filter((item) => sameScore(item, target) && item.op === "save").pop();
    const source = queued && queued.op === "save" ? queued : refused || button.dataset;
    const exists = Boolean(button.dataset.routine) || (queued && queued.op === "save");
    dialog.dataset.gymnast = button.dataset.gymnast;
    dialog.dataset.name = button.dataset.name;
    dialog.dataset.team = button.dataset.team;
    dialog.dataset.apparatus = live.dataset.apparatus;
    dialog.dataset.rotation = live.dataset.rotation;
    dialog.dataset.id = button.dataset.routine || (queued && queued.id) || uuid4();
    document.getElementById("entry-name").textContent = button.dataset.name;
    document.getElementById("entry-team").textContent = button.dataset.team;
    document.getElementById("entry-error").textContent = refused ? `Nicht gespeichert: ${refused.error}` : "";
    document.getElementById("entry-delete").hidden = !exists;
    const f = fields();
    f.d.value = comma(source.d);
    f.e.value = comma(source.e);
    f.nd.value = source.nd && source.nd !== "0,00" ? comma(source.nd) : "";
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
    if (!item.d && !item.e && !item.nd) return "Bitte mindestens einen Wert eingeben (D, E oder ND).";  // empty counts as 0
    if ([item.d, item.e, item.nd].some((value) => value && Number.isNaN(parse(value)))) {
      return "Bitte Zahlen mit höchstens 2 Nachkommastellen eingeben.";
    }
    if (item.e && parse(item.e) > 10000) return "E darf höchstens 10 sein.";
    return "";
  }

  // A new entry for the gymnast replaces the rejected one in the list.
  function dismissRejected(item) {
    store(FAILED_KEY, load(FAILED_KEY).filter((failed) => !sameScore(failed, item)));
  }

  if (form) {
    form.addEventListener("input", updateTotal);
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      const item = submission("save");
      const problem = check(item);
      if (problem) {
        document.getElementById("entry-error").textContent = problem;
        return;
      }
      dialog.close();
      dismissRejected(item);
      enqueue(item);
    });
    document.getElementById("entry-delete").addEventListener("click", function () {
      if (!window.confirm(`Übung von ${dialog.dataset.name} löschen?`)) return;
      dialog.close();
      const item = submission("delete");
      dismissRejected(item);
      enqueue(item);
    });
    document.getElementById("entry-cancel").addEventListener("click", () => dialog.close());
    // Catch up on a refresh that was held back while the dialog was open.
    dialog.addEventListener("close", function () {
      if (skippedSwap) {
        skippedSwap = false;
        refreshNow();
      }
    });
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

  function logoutQuestion(unsent) {
    let question = "Abmelden? Zum erneuten Anmelden brauchen Sie den Zettel mit den Zugangsdaten.";
    if (unsent > 0) {
      question += "\n\n" + (unsent === 1
        ? "1 Wertung ist noch nicht gesendet. Sie bleibt auf diesem Tablet und wird gesendet,"
        : `${unsent} Wertungen sind noch nicht gesendet. Sie bleiben auf diesem Tablet und werden gesendet,`) +
        " sobald sich dieses Kampfgericht wieder anmeldet.";
    }
    return question;
  }

  document.addEventListener("submit", function (event) {
    if (event.target.id === "logout-form") {
      if (!window.confirm(logoutQuestion(load(QUEUE_KEY).length))) event.preventDefault();
      return;
    }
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
    if (!window.tabletIdle()) {
      event.detail.shouldSwap = false;
      skippedSwap = true;
    }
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
  // A message such as "… ist abgeschlossen. Vielen Dank!" belongs to its rotation and apparatus:
  // it goes once the panel moves on.
  function place() {
    const live = document.getElementById("live");
    return live ? live.dataset.rotation + ":" + live.dataset.apparatus : "";
  }
  let shownPlace = null;
  document.addEventListener("htmx:afterSwap", function () {
    if (place() !== shownPlace) {
      document.querySelectorAll("main > .messages").forEach((element) => element.remove());
      shownPlace = place();
    }
    render();
  });

  window.addEventListener("online", send);
  setInterval(send, RETRY_MS);
  setInterval(updateConnection, 1000);
  document.addEventListener("DOMContentLoaded", function () {
    shownPlace = place();
    render();
    send();
  });

  // For tests in a browser without a server.
  // unsent(): reported with every refresh, so that organizers see waiting scores (§10).
  window.saarTablet = {
    enqueue, send, render, uuid4, completeQuestion, logoutQuestion, queueKey: QUEUE_KEY,
    unsent: function () { return load(QUEUE_KEY).length; },
  };
})();
