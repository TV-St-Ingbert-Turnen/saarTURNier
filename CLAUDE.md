# saarTURNier

Scoring system for a team gymnastics competition. Judges panels enter scores on tablets, organizers run the competition, and visitors see published results.

## Status

**Fresh start.** The previous experimental implementation (FastAPI + Next.js + MariaDB) was removed on purpose. Do not restore it or reuse its design. Only `docs/` remains.

**Stack:** Python (decided). The web framework is not chosen yet; the leading option is Django (its admin covers most organizer setup) with server-rendered templates, htmx and SQLite. Confirm the framework with the user before scaffolding. The hosting target is open.

## Source of truth

- **`docs/spec.md` is the only binding specification.** Domain rules, state models, roles, aggregation and the required results views all come from it. Its version and changelog are at the top of the file; git holds the history.
- Earlier spec drafts and the old implementation plan are superseded. They live only in git history; don't revive them.
- If the code and the spec disagree, the spec wins. If the spec is ambiguous, ask. Don't guess. When a decision changes the spec, update `docs/spec.md` and its changelog.
- Section 12 of the spec is the end-to-end acceptance test. Keep it passing.

## Design principles

The scale is small: about 15 teams, about 20 judges, up to 300 viewers, about 500 routines per competition, and 1–2 developers. With everyone polling, the load is roughly 40 requests per second with 1–5 KB responses. Keep the system lightweight:

- **One server-rendered app, one process.** No separate SPA/API split, no Node build step unless clearly needed.
- **SQLite by default** (WAL mode). Use a database server only if hosting forces it.
- **Session cookies for login**, not JWT.
- **Live updates by polling** (judges 3–5 s, organizers 2 s, public 5–10 s) or server-sent events. No WebSockets or Redis.
- **Fixed rules live in code, not in database tables**: the 8 apparatus, the 4 apparatus pairs, and the rotation order.
- **Derive state instead of storing it**, wherever the spec defines it as derived (see below).
- **Prefer plain code over frameworks and abstractions.** Aggregation of a few hundred rows is done in application code, not clever SQL.
- **No feature beyond the spec.** In particular, no audit log or score history (explicit non-goal), no tie-breaks, no multi-competition support, no configurable rules engine, no team self-registration (possible future feature only).

## Domain cheat sheet (summary of the spec; check it for details)

- **Apparatus pairs, fixed order:** 1 Floor (W/M), 2 Vault (W/M), 3 Uneven Bars (W) / Horizontal Bar (M), 4 Balance Beam (W) / Parallel Bars (M).
- **Rotation groups:** 1–4. Each rotation covers *all* groups, and each group is on a different apparatus pair. Groups rotate in fixed order.
- **Rosters:** gymnasts (name, gender, team) are set up before the competition, by hand or by CSV import. Organizers can change rosters while the competition runs.
- **Routines:** 0–3 per team × apparatus × gender. Block a 4th. A gymnast performs at most once per apparatus; block a second routine. Routines are created on score entry, when the judge selects a gymnast from the roster (no typed names).
- **Score:** `Total = D + E − Neutral`. The frontend calculates it live; the backend recomputes it. Store scores as integers (thousandths), not floats.
- **Aggregation:** per team and apparatus pair, sum the best 2 scores per gender, then add the men's and women's subtotals. The team total is the sum over the pairs.
- **Rotation state:** `PENDING → ACTIVE → COMPLETED`, irreversible. Only an organizer can end a rotation, and only once every group's apparatus pair is complete. Ending a rotation publishes its scores.
- **Panel side state:** `INACTIVE → OPEN → COMPLETED`. An organizer may reopen a side (`COMPLETED → OPEN`) only while its rotation is ACTIVE. INACTIVE/OPEN follow from the rotation state.
- **Apparatus pair state** is derived: it is COMPLETED when both sides are COMPLETED.
- **Fairness invariant (core rule):** all gymnasts performing on an apparatus are scored by the same judges. So each gender-specific apparatus has exactly one panel for the whole competition. A panel may cover several apparatus, but never two that are in use in the same rotation. Validate this when the competition is set up.
- **Roles:** visitors (no login, see published scores only), judges panels (one login per panel, may edit only their gender and only while their side is OPEN), organizers (may edit any score at any time; edits never change state).
- **Offline:** judges' tablets buffer score submissions locally and retry. Submissions must be idempotent (client-generated routine IDs).
- **Results views:** individual results (per team, one row per gymnast, D/E/neutral/Total per apparatus, counting scores marked) and a team ranking (rank, team, pair subtotals, points). Both have a rotation selector that defaults to the most recently published rotation. A separate public progress view shows rotation states and serves as the schedule. See spec §9.2–9.3.
- **Archive:** once closed, a competition is read-only in the UI.

## Working conventions

- Branches: `main` is production-ready, and `mvp` is active development. Open PRs against `mvp`.
- Commit and push to GitHub regularly, at meaningful stages rather than after every small change. A stage is a coherent step that works on its own: for example a finished feature, a completed refactoring, a spec update, or a set of passing tests for one area. Don't commit broken or half-done work.
- Write clear commit messages: a short summary line in the imperative with a type prefix (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`), then a body explaining *why* when the change is not obvious.
- Write tests for state transitions, the fairness invariant, the routine limit and aggregation. These are the parts where bugs would distort results.
- Write tests for the state machines early, before building the UI on top of them.
- Keep the number of dependencies small. Justify each new one.
- Secrets (database credentials, session keys) go in a `.env` file that is never committed.
- Before relying on a runtime or service in production, confirm the hosting provides it.
- Update this file when the stack is decided or the architecture changes.
