# saarTURNier

Scoring system for a team gymnastics competition. Judges panels enter scores on tablets, organizers run the competition, and visitors see published results.

## Status

**Fresh start.** The previous experimental implementation (FastAPI + Next.js + MariaDB) was removed on purpose. Do not restore it or reuse its design. The new project is set up as a Django skeleton; the domain is being built.

**Stack (decided):** Python 3.13, **Django** with server-rendered templates and **htmx**, and **SQLite** (WAL mode).

- Use Django's built-in parts instead of extensions or custom code: the admin for organizer setup screens, `django.contrib.auth` for organizer accounts and judges panel logins, forms, and migrations.
- No frontend framework and no Node build step. The judge tablet (live total, offline queue, connection status) uses a small amount of plain JavaScript.
- Hosting: first a local laptop, later a server running Python. SQLite is expected to be enough on the server too. To keep a later move to PostgreSQL a configuration change, go through the ORM only (no raw SQL) and avoid SQLite-specific behaviour.
- On the Windows dev machine, call Python via the `py` launcher; `python` is only the Microsoft Store alias.

## Commands (Windows dev machine)

- Run tests: `.\.venv\Scripts\pytest.exe`
- Django checks: `.\.venv\Scripts\python.exe manage.py check`
- Dev server: `.\.venv\Scripts\python.exe manage.py runserver`
- New migrations after model changes: `.\.venv\Scripts\python.exe manage.py makemigrations`
- CI (`.github/workflows/tests.yml`) runs the migration check, Django checks and pytest on every push.

## Code layout

- `competition/rules.py` holds the competition rules as **plain Python with no Django or database access**: schedule, panel pair assignment, routine limits, score parsing, state transitions, aggregation. Views and models call into it; keep rules out of views, templates and models.
- `competition/models.py` stores the data; each model's `clean()` checks its rules via `rules.py`, so the admin and all forms enforce them. The competition stores only its state, ended rotations, completed apparatus and whether the final results are published; `Competition.status` turns them into a `rules.CompetitionStatus`.
- `competition/services.py` holds actions that change state or need a lock (start, complete/reopen apparatus, end rotation, publish the final results, close, idempotent `save_routine`). Views call these instead of changing state themselves.
- `competition/views.py` is the organizer control (`/steuerung/`: start, end rotation, complete or reopen an apparatus, publish the final results, close; team ranking and individual results, named like the public views). Pages poll every 2 s with htmx (`hx-trigger="every 2s"` + `hx-select`); actions are plain POSTs that send the displayed rotation, so stale pages and double clicks are rejected. htmx is vendored in `competition/static/competition/vendor/`. Light/dark: `static/competition/theme.js` sets `html[data-theme]` from the system setting or the header switch (Steuerung and public views; the tablet follows the setting), stored under the admin's `theme` key so both match; `app.css` holds both palettes. The team ranking (`/steuerung/mannschaftswertung/`) and the best per apparatus (`/steuerung/geraetebeste/`) are the public ones plus the active rotation's unpublished scores. The individual results (`/steuerung/einzelergebnisse/`) are a per-team score sheet like the public results (`competition/scoresheet.py`: one column per apparatus pair, women's section first, then men's); cells save one at a time (`save_cell`), and polling pauses while a cell has unsaved input (`score_sheet.js`). Browser score arithmetic lives in `static/competition/scores.js` and mirrors `rules.py`.
- `competition/public_views.py` holds the public views (no login): team ranking `/wettkampf/<id>/`, individual results `.../einzel/` (rotation and apparatus filter), progress `.../ablauf/`, best per apparatus `.../geraetebeste/` (only once the final results are published); `/` opens the default competition (§9.4): the running one, or the last archived one while a new one is still in setup. `competition/results.py` loads only published routines and builds the ranking and team tables with `rules.py`. On phones the views fit the screen width: the ranking folds the pair subtotals under the team name, the individual results show one apparatus pair at a time (tabs in `static/competition/public.js`); whenever a single pair is shown, only gymnasts with a routine on it are listed, and a team that has not reached it gets one line, the progress view becomes one block per rotation. Pages poll every 10 s (not once the competition is archived: nothing changes any more); responses carry an ETag from the published data, so polls get 304 while nothing changes. Until the competition is archived, a status line names the running rotation and the time of the last successful poll (`live_status.js`, also on the organizer pages), and warns after 30 s without contact; the warning then sticks to the bottom of the screen.
- `competition/judge_views.py` is the judges panel tablet (`/kampfgericht/`, login at `/kampfgericht/anmelden/`): only panel logins of a non-archived competition get in. `competition/tablet.py` builds the page state; `services.judge_save_routine` / `judge_delete_routine` / `judge_complete_apparatus` check every rule on the server. Scores go out as JSON from `static/competition/tablet.js`, which queues them in localStorage while offline and resends them; the client generates the routine id and the server upserts by gymnast + apparatus, so resending is idempotent. The page polls every 4 s, and completing the apparatus is blocked while the queue is not empty. Questions (delete, complete with a per-team overview, log out) use the tablet's own `<dialog>`, not `confirm()`; a new rotation shows a notice until a judge confirms it. Each poll sends the queue length; `JudgesPanel.tablet_seen` / `tablet_unsent` record it so that `/steuerung/` shows each open apparatus's tablet status. The login slips carry a QR code (`segno`) with a signed link (`judge_views.qr_token`) that includes a hash of the password, so a new password invalidates it; opening it asks for one tap (POST) to log in.
- `competition/admin.py` is the organizer setup UI (Django admin), with its templates in `competition/templates/admin/competition/` (credentials print sheet). Setup data locks when the competition starts; archived competitions are read-only. Judge names are entered for all panels on the competition page (comma-separated); `services.setup_checklist` lists start problems and hints with links, shown there and on `/steuerung/`. The competition is the central entity: `config/admin_site.py` lists it first and shows the current competition on the admin home (`templates/admin/saarturnier_index.html`), its page links to its teams, judges panels and routines, and lists filter by competition (default: the current one). The routine form (`competition/static/competition/routine_form.js`) shows the total live; the server recalculates it.
- Tests live next to the code in `tests/` packages and use pytest.
- Code, identifiers and comments are in English; the user interface is German.

## Source of truth

- **`docs/spec.md` is the only binding specification.** Domain rules, state models, roles, aggregation and the required results views all come from it. Its version and changelog are at the top of the file; git holds the history.
- Earlier spec drafts and the old implementation plan are superseded. They live only in git history; don't revive them.
- If the code and the spec disagree, the spec wins. If the spec is ambiguous, ask. Don't guess. When a decision changes the spec, update `docs/spec.md` and its changelog.
- Section 12 of the spec is the end-to-end acceptance test (`competition/tests/test_walkthrough.py`). Keep it passing.

## Design principles

The scale is small: about 15 teams, about 20 judges, up to 300 viewers, about 500 routines per competition, and 1–2 developers. With everyone polling, the load is roughly 40 requests per second with 1–5 KB responses. Keep the system lightweight:

- **One server-rendered app, one process.** No separate SPA/API split, no Node build step unless clearly needed.
- **SQLite by default** (WAL mode). Use a database server only if hosting forces it.
- **Session cookies for login**, not JWT. Organizers have personal accounts; each judges panel has one login.
- **Live updates by polling** (judges 3–5 s, organizers 2 s, public 5–10 s) or server-sent events. No WebSockets or Redis.
- **Fixed rules live in code, not in database tables**: the 8 apparatus, the 4 apparatus pairs, and the rotation order.
- **Derive state instead of storing it**, wherever the spec defines it as derived (see below).
- **Prefer plain code over frameworks and abstractions.** Aggregation of a few hundred rows is done in application code, not clever SQL.
- **No feature beyond the spec.** In particular, no audit log or score history (explicit non-goal), no tie-breaks for teams (equal totals share a rank; between gymnasts only Total → E → D, spec §8/§9.5), no concurrent competitions (a series over time is supported, see spec §1), no configurable rules engine, no team self-registration (possible future feature only).

## Domain cheat sheet (summary of the spec; check it for details)

- **Apparatus:** always one of the 8 gender-specific apparatus. They form 4 pairs in fixed order: 1 Floor (W/M), 2 Vault (W/M), 3 Uneven Bars (W) / Horizontal Bar (M), 4 Balance Beam (W) / Parallel Bars (M).
- **Rotation groups and schedule:** 1–4 groups, but always 4 rotations. Teams are distributed automatically (group sizes differ by at most one); organizers can move teams during setup. Group *g* starts on pair *g* and moves to the next pair each rotation; pairs without a group are idle. Every team performs on every pair once, so a routine's rotation follows from the schedule.
- **Team members:** gymnasts (name, gender, team) are registered before the competition, by hand (CSV import is a possible future feature, spec §11). Organizers can change team members while the competition runs; a gymnast with routines can be renamed but not deleted or moved. Gymnasts without routines can move to another team of the same competition (e.g. during setup).
- **Routines:** 0–3 per team × apparatus. Block a 4th. A gymnast performs at most once per apparatus; block a second routine. Routines are created on score entry, when the judge selects a gymnast from the team members (no typed names).
- **Score:** `Total = D + E − Neutral`. The frontend calculates it live; the backend recomputes it. Input: 2 decimals (3 possibly later), one neutral value, D ≥ 0, 0 ≤ E ≤ 10, neutral ≥ 0; a total below 0 counts as 0. Store scores as integers (thousandths), not floats.
- **Aggregation:** per team and apparatus pair, sum the best 2 scores per apparatus, then add the men's and women's subtotals. The team total is the sum over the pairs. Among equal scores, the higher E, then the higher D, then the routine entered first counts (`ScoredRoutine.rank_key`; the sum is unchanged).
- **Best per apparatus:** top 3 per apparatus with the same order; places equal in Total, E and D are shared, so a list can be longer. Public only with the final results.
- **Competition state:** `SETUP → RUNNING → ARCHIVED`. The organizer starts the competition, which starts rotation 1 and locks teams, groups and panel assignments (team members stay editable). After rotation 4 the organizer publishes the final results (e.g. at the award ceremony), then may close.
- **Rotation state:** `PENDING → ACTIVE → COMPLETED`, irreversible. Only an organizer ends a rotation, and only once every group's apparatus pair is complete. Ending a rotation publishes its scores and starts the next rotation automatically; rotation 4 is published only by the separate "publish final results" action, which also makes the best per apparatus public. Organizer corrections to earlier rotations show up in the public views at the next refresh.
- **Apparatus state (per rotation):** `INACTIVE → OPEN → COMPLETED`, for each apparatus in use; idle apparatus have none. The judges panel marks its apparatus as completed (also with 0 routines); an organizer can do it in the panel's place. An organizer may reopen one apparatus (`COMPLETED → OPEN`) only while its rotation is ACTIVE. INACTIVE/OPEN follow from the rotation state. The old term "judges panel side" is no longer used.
- **Apparatus pair state** is derived: it is COMPLETED when both of its apparatus are COMPLETED.
- **Fairness invariant (core rule):** all gymnasts performing on an apparatus are scored by the same judges. A **judges panel pair** (one women's + one men's panel, moving together; no login or state of its own) is assigned to apparatus pairs **once per competition**. Each apparatus pair has exactly one judges panel pair; a judges panel pair may cover several apparatus pairs only if they are never in use in the same rotation, and moves between them following the schedule. The system always uses the minimum: 4 groups → 4, 3 groups → 4, 2 groups → 2, 1 group → 1. It creates the judges panels with generated logins and assigns them automatically (`rules.default_panel_pair_assignment`, `services.sync_judges_panels`); organizers only enter judge names (at least one per panel) and print the logins. Everything locks when the competition starts.
- **Roles:** visitors (no login, see published scores only), judges panels (one login per panel; act only on the apparatus they cover in the active rotation, and only while it is OPEN), organizers (start the competition, complete an apparatus in place of its panel, end rotations, and may add, edit and delete routines at any time while the competition is RUNNING, within the routine limits; routine changes never change state).
- **Offline:** judges' tablets buffer score submissions locally and retry. Submissions must be idempotent (client-generated routine IDs).
- **Results views:** individual results (per team, one row per gymnast, D/E/neutral/Total per apparatus, counting scores marked) and a team ranking (rank, team, pair subtotals, points). Both have a rotation selector (default and maximum: the latest published rotation) and show everything published up to the selected rotation. The individual results have one column per apparatus pair (women first, then men, each under a header with their apparatus) and an apparatus pair filter (one column). A separate public progress view shows rotation states and serves as the schedule. See spec §9.2–9.3.
- **Competitions over time:** each competition has a name and a date; several per year are possible, but at most one is not archived. Each starts empty (no copying from earlier ones); judges panel logins belong to one competition.
- **Archive:** once closed, a competition is read-only in the UI and stays publicly viewable via a competition selector.

## Working conventions

- Branches: `dev` is active development; commit and push there. `main` holds released versions only: when a version is ready, open a PR from `dev` into `main`, merge it with a merge commit, and tag the merge commit on `main`. `mvp` is frozen at v0.1.0 (the first complete version); never commit to it.
- Versions: Semantic Versioning with annotated tags `vMAJOR.MINOR.PATCH` on `main` (`v0.1.0` is the MVP). While in 0.x, raise MINOR for a release with new features and PATCH for fixes only.
- Commit and push to GitHub regularly, at meaningful stages rather than after every small change. A stage is a coherent step that works on its own: for example a finished feature, a completed refactoring, a spec update, or a set of passing tests for one area. Don't commit broken or half-done work.
- Write clear commit messages: a short summary line in the imperative with a type prefix (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`), then a body explaining *why* when the change is not obvious.
- Write tests for state transitions, the fairness invariant, the routine limit and aggregation. These are the parts where bugs would distort results.
- Write tests for the state machines early, before building the UI on top of them.
- Keep the number of dependencies small. Justify each new one.
- Secrets (database credentials, session keys) go in a `.env` file that is never committed.
- Before relying on a runtime or service in production, confirm the hosting provides it.
- Update this file when the stack is decided or the architecture changes.
