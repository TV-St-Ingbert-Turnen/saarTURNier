# saarTURNier System – Specification (v1.28)

## Purpose

This document defines the **binding specification** for the saarTURNier System.
It captures domain rules, state models, workflows, roles, aggregation logic and the
required views with enough precision for implementation.

This document prescribes **no frameworks or code**, only behaviour and architectural intent.

### Changelog

- **v1.28**
  - Ending the 4th rotation locks the judges panels but does not publish it. The organizer publishes the final results in a separate step, for example at the award ceremony; this publishes the 4th rotation and the best per apparatus. Until then the public views say that the final results follow. The competition can be closed only after that (§2.3, §7.1, §7.6, §9.1, §9.5, §10). Walkthrough step 15 adjusted (§12).
- **v1.27**
  - Organizers see which apparatus still keep the active rotation from ending on the apparatus cards of the control page; the separate list with links is gone. The control page also lists the teams of each rotation group (§2.3).
  - The public views of an archived competition do not refresh, since nothing changes any more (§10).
- **v1.26**
  - When a new rotation starts, the judges tablet says so and names the panel's apparatus and group (or the break) until a judge confirms it (§10).
  - Organizer pages, like the public views, say when they last reached the server and warn after about 30 seconds without contact; on all of these pages the warning stays in view while scrolling (§10).
- **v1.25**
  - Organizers see which apparatus still keep the active rotation from ending, each with a link to it. When they complete an apparatus in place of a judges panel whose tablet is disconnected or has unsent scores, the confirmation warns that those scores will be rejected (§2.3).
  - The public views of a competition that is not archived say which rotation is running (its results appear once it ends) and when the page last reached the server; after about 30 seconds without contact they say that the results may not be current (§10).
  - An empty score input counts as 0; at least one of D, E and neutral deductions must be entered (§5.1).
- **v1.24**
  - Two possible future features: a top scorer per competition, and importing the results of earlier competitions from 2015 onwards (§11).
- **v1.23**
  - While a new competition is still in setup, the public views open the most recent archived competition by default, so visitors keep seeing the last results until the new competition starts (§9.4). Walkthrough step 17 adjusted (§12).
- **v1.22**
  - Among equal scores on an apparatus, the higher E score, then the higher D score decides which routines count; if those are equal too, the routine entered first counts. The sums do not change (§8).
  - New view "best per apparatus": the top 3 gymnasts of each apparatus, with the same tie-break; places that remain equal are shared. Organizers see it at any time with all entered scores; the public sees it once the competition is closed (§2.3, §9.5).
  - Equal team totals still share a rank (§9.2, §11).
- **v1.21**
  - Each login slip carries a QR code that logs its tablet in with one tap; a new password invalidates it (§2.2).
  - The judges panel view names the panel's next assignment, and the completion question states how many routines were entered (§2.2).
  - Before the start, the organizer sees what still prevents it, with links to where it is fixed, and hints that do not prevent it (§2.3, §7.1).
  - Organizers see for each open apparatus whether its panel's tablet is connected and how many scores it has not sent yet (§2.3, §10).
- **v1.20**
  - When the individual results show a single apparatus pair (apparatus filter, or one pair at a time on phones), they list only gymnasts with a routine on that pair; a team that has not performed on that pair yet shows one line naming the rotation in which it will (§9.2).
- **v1.19**
  - The individual results no longer highlight the routines of the selected rotation; only the counting scores are marked (§9.2).
- **v1.18**
  - A team's subtotal for an apparatus pair it has not performed on yet, up to the selected rotation, is shown as "–" instead of 0.00 (§9.2).
  - The progress view names the teams of each rotation group (§9.3).
  - The competition selector is offered only when there is more than one competition (§9.4).
  - The public views must be usable on a phone without scrolling sideways (§9.2).
- **v1.17**
  - Walkthrough step 11 describes how the judges panel pairs follow their routes: with 2 groups, one moves from Floor to Bars, the other stays on Vault for the next group (§12). Wording only.
- **v1.16**
  - The individual results have one column per apparatus pair instead of six apparatus columns. Each team table lists the women first, under a header naming the women's apparatus, then the men under the men's apparatus; the footer shows the apparatus pair subtotals. The apparatus filter selects one apparatus pair (§9.2).
- **v1.15**
  - Organizers can mark an apparatus as completed in place of its judges panel, for example when the panel forgot to (§2.3, §6.1).
- **v1.14**
  - CSV import of team members and the results export (CSV, print view) become possible future features (§2.3, §4.1, §11). Team members are entered by hand.
  - Walkthrough step 2 adjusted (§12).
- **v1.13**
  - Organizers see the team ranking including the scores of the active rotation, which are not published yet (§2.3).
- **v1.12**
  - The individual results offer an apparatus filter that shows a single apparatus column (§9.2).
- **v1.11**
  - Organizers add, edit and delete routines only while the competition is running (§2.3).
  - Organizers can move a gymnast to another team as long as the gymnast has no routines, in particular during setup (§4.1).
- **v1.10**
  - Judges panels, judges panel pairs and their logins are created and assigned automatically, always with the minimum number of judges panel pairs (§2.2, §2.3, §7.1).
  - Organizers enter the names of the judges of each panel, at least one per panel (§2.2, §7.1).
  - Generated logins are printed as one slip per tablet (§2.2, §2.3).
  - Walkthrough step 3 adjusted (§12).
- **v1.9**
  - Competitions over time: each competition has a name and a date; several per year are possible, but only one is not archived at any time. Each competition starts empty, and judges panel logins belong to one competition (§1, §2.2, §7.1).
  - Public competition selector: visitors can view archived competitions (§2.1, §9.4).
  - Walkthrough: creating the next competition (§12).
- **v1.8**
  - Organizers have personal accounts (§2.3).
- **v1.7**
  - Competition state model: organizers explicitly start the competition, which starts the first rotation; afterwards no teams can be added (§7.1).
  - A competition always has 4 rotations; with fewer than 4 groups, unused apparatus pairs are idle (§3.2, §7.3).
  - Ending a rotation starts the next one automatically (§7.5, §7.6).
  - "Apparatus" always means one of the 8 gender-specific apparatus (§3.1).
  - The term "judges panel side" is replaced: states belong to the apparatus within a rotation (§6). A women's and a men's judges panel form a "judges panel pair", which is assigned to apparatus pairs once per competition and moves with the schedule (§2.2).
  - "Roster" is replaced by "team members" (§4.1).
  - Teams are distributed to rotation groups automatically, with manual adjustment (§3.2).
  - Organizers may add, edit and delete routines at any time (§2.3).
  - Routine limits and aggregation are keyed by team and apparatus; the rotation follows from the schedule (§4.3, §8).
  - Score input rules (§5.1).
  - Results views show everything published up to the selected rotation (§9.2).
  - The public sees scores only after publication, including later organizer corrections (§10).
  - Walkthrough extended (§12).
- **v1.6**
  - Gymnasts are preconfigured in team rosters, and judges select a gymnast to score (§4.1–4.3).
  - A gymnast may perform at most one routine per apparatus (§4.3).
  - Judges may delete their own routines (§2.2).
  - New organizer functions: roster management with CSV import, late roster changes, panel credentials, score overview, results export (§2.3).
  - Judges panel rules restated around the core fairness rule: all gymnasts on an apparatus are scored by the same panel (§2.2).
  - Required results views with a rotation selector, and a public competition progress view (§9.2, §9.3).
  - Connection status and polling intervals (§10).
  - Test competition walkthrough (§12).
- **v1.5** – Fairness invariant on judges panel usage; baseline for the restart.

---

## 1. Scope & Core Assumptions

- The system holds a series of competitions, typically one per year; several per year must be possible
- Each competition has a **name** and a **date** (day, month and year)
- At most **one competition is not archived** at any time. A new competition can be created only after the previous one is archived (§7.1)
- Each competition starts empty: its teams, team members, judges panels (with their logins), judges panel pairs and routines belong to it alone. Nothing is copied from earlier competitions, and gymnasts are not linked across competitions
- Archived competitions are **read-only via UI** and remain publicly viewable (§9.4)
- Corrections to archived data require **direct database changes**
- The system is **domain-specific**, not a generic scoring framework

---

## 2. Roles & Permissions

### 2.1 Visitors / Athletes
- No login
- Read-only access
- See:
  - published scores (individual results, see §9.2)
  - team rankings (§9.2)
  - competition progress and schedule (§9.3)
  - the same views for archived competitions (§9.4)
- Athletes and visitors are the same role
- Views must be usable on phones, tablets and desktops

### 2.2 Judges Panels

#### Terms
- A **judges panel** consists of one or more judges who act as a single unit. It is either a **women's panel** or a **men's panel** and scores only apparatus of its gender.
- A **judges panel pair** consists of one women's and one men's judges panel that always work together and move together. A judges panel pair is assigned to apparatus pairs: its women's panel judges the pair's women's apparatus, its men's panel the men's apparatus. The judges panel pair has no login or state of its own; each of its two judges panels acts on its own apparatus.
- Organizers record the **names of the judges** of each judges panel (at least one). The names are for information only; scores belong to the panel, not to a judge (§11).

#### Access
- One login **per judges panel** (no individual judge identities)
- One tablet per judges panel
- Judges panels and their logins belong to one competition; a new competition gets new judges panels with new logins. Logins of an archived competition no longer grant any access
- The system generates usernames and passwords. Organizers print them as one slip per tablet. A password can be shown only when it is generated; generating a new one logs out a tablet that still uses the old one
- Each slip also carries a QR code that opens the login of its panel, so that a tablet logs in with one tap instead of typing. The QR code is as secret as the password next to it; generating a new password makes it invalid

#### Fairness & Assignment Invariant (Critical)

**Core rule: all gymnasts performing on an apparatus are scored by the same judges.**
This holds across all rotation groups and all rotations of the competition, so that
every score on an apparatus is comparable.

This leads to the assignment rules:

- Each apparatus pair is assigned **exactly one judges panel pair** for the entire competition.
  Each apparatus is therefore scored by exactly one judges panel; no other panel may ever score it.
- A judges panel pair **may cover several apparatus pairs**, as long as these are **never in use in the same rotation**.
- In each rotation, a judges panel pair judges the apparatus pair it covers that is in use in that rotation (at most one).
  When its covered pairs are in use in different rotations, the judges panel pair moves from apparatus pair to apparatus pair.
- Because of the core rule, these moves follow entirely from the assignment and the schedule (§3.2). The system always uses the **minimum number** of judges panel pairs (table below) and assigns them **once per competition**, not per rotation.
- With the schedule of §3.2, this means:

  | Rotation groups | Judges panel pairs needed | Movement |
  |---|---|---|
  | 4 | 4 | None; every apparatus pair is in use in every rotation |
  | 3 | 4 | None; every apparatus pair is in use together with every other one in some rotation |
  | 2 | 2 | One covers Floor and Bars, the other Vault and Beam / Parallel Bars; each alternates between its two pairs |
  | 1 | 1 | Follows the group through all 4 apparatus pairs |

- The system creates the judges panels, judges panel pairs and their logins and assigns them during setup, following the number of rotation groups. When the number of groups changes during setup, it adjusts them. Organizers cannot add, delete or reassign judges panels.
  The assignment locks when the competition starts (§7.1). The system shows each judges panel pair's route through the rotations.

- Women's and men's judges panels score independently according to their respective rules.

#### Permissions
- A judges panel acts only on **the apparatus it covers in the active rotation** (at most one). On that apparatus it may:
  - enter scores
  - edit scores
  - delete routines (for example a score entered for the wrong gymnast)
  - mark the apparatus as completed
- Entering, editing and deleting is possible only while the apparatus is OPEN (§6.1)
- Judges panels are strictly constrained by rotation and apparatus state

#### Judges Panel View
- The judges panel sees the teams of the rotation group currently at its apparatus, with the gymnasts of the panel's gender
- If the panel covers no apparatus in the active rotation (its apparatus are idle), the view says so
- To enter a score, the judge **selects a gymnast** from the team members; names are never typed in
- Recommended layout: a **team view** showing all gymnasts of one team at once, where the score is entered for the gymnast currently performing
- For each team, the view shows how many routines have been entered on this apparatus (for example "2 of 3")
- The view shows the connection status (§10)
- Before the competition starts, during a pause and after its apparatus is completed, the view names the panel's next assignment (rotation, apparatus, rotation group)
- Before marking the apparatus as completed, the panel confirms; the question states how many routines were entered on the apparatus in this rotation

### 2.3 Organizers
- Full control role
- Each organizer has a **personal account** (own login and password); organizers can manage the organizer accounts
- May:
  - start the competition (§7.1)
  - add, edit and delete routines **at any time while the competition is RUNNING**, regardless of rotation or apparatus state; the routine limits of §4.3 still apply. During setup there are no routines, and archived competitions are read-only
  - mark an **apparatus** as completed in place of its judges panel within an ACTIVE rotation, for example when the panel forgot to (§6.1)
  - reopen an **apparatus** within an ACTIVE rotation (§6.2)
  - end rotations explicitly; this publishes the rotation's results and starts the next rotation (§7.6), except for the 4th rotation
  - publish the final results after the 4th rotation, for example at the award ceremony (§9.1)
  - close the competition (§7.1)
- Organizer changes to routines **never change rotation state**

#### Competition Setup
- Create the competition (name and date) and its rotation groups
- Create teams; teams are distributed to rotation groups automatically (§3.2), and organizers may move teams between groups
- Manage team members (gymnasts with name and gender) by hand in the system
- See the judges panels, judges panel pairs and their routes, which the system creates and assigns (§2.2)
- Enter the names of the judges of each judges panel (at least one per panel)
- Print the logins of all judges panels, or generate a new password for single panels
- Teams can be added, moved and deleted **only during setup** (§7.1)
- Before the start, see what still prevents it (§7.1), each with a link to where it is fixed, and hints that do not prevent it: teams without team members, and logins that have not been printed yet

#### During the Competition
- Change team members while the competition is running (for example add a late substitute or fix a name). Only organizers can do this. A gymnast who has routines can be renamed but not deleted.
- See an overview of all scores, filterable by rotation and apparatus; organizers add, edit and delete routines there
- See the team ranking as in §9.2, including the scores of the active rotation; it states which scores are not published yet
- See the best per apparatus (§9.5) at any time, with all scores entered so far, including unpublished ones
- See for each open apparatus whether its judges panel's tablet is connected and how many scores it has not sent yet (§10)
- See which apparatus still keep the active rotation from ending (§7.6), each with its state
- See the teams of each rotation group
- When completing an apparatus in place of its judges panel while the panel's tablet is disconnected or has unsent scores, get a warning first: scores that the tablet sends after completion are rejected

---

## 3. Competition Structure

### 3.1 Apparatus & Apparatus Pairs (Fixed)

There are **8 apparatus**, each for one gender only. Women and men are scored differently, even on Floor and Vault.
Throughout this document, **apparatus** always means one of these 8 gender-specific apparatus.

The 8 apparatus form **4 apparatus pairs**, in this fixed order:

| Pair | Women | Men |
|------|-------|-----|
| 1. Floor | Floor (women) | Floor (men) |
| 2. Vault | Vault (women) | Vault (men) |
| 3. Bars | Uneven Bars | Horizontal Bar |
| 4. Beam / Parallel Bars | Balance Beam | Parallel Bars |

### 3.2 Rotation Groups & Schedule

- 1 to 4 rotation groups
- Teams are distributed to the groups **automatically**, so that all groups have the same number of teams or differ by at most one. This keeps the rotations similar in length.
- Organizers may move teams between groups manually during setup
- A competition always has **4 rotations**
- In each rotation, every group is assigned exactly **one apparatus pair**
- Schedule: group *g* starts on pair *g*. In each following rotation, every group moves on to the next pair in the order of §3.1 (after pair 4 comes pair 1).
- With fewer than 4 groups, the pairs without a group are **idle** in that rotation
- As a result, every team performs on every apparatus pair exactly once, in a known rotation

---

## 4. Teams, Gymnasts & Routines

### 4.1 Teams & Team Members

- Each team has a list of **team members** (gymnasts). A gymnast has a name, a gender and belongs to exactly one team.
- Team members are registered **before the competition** by organizers, by hand (§2.3).
- Organizers may change team members during the competition (§2.3). A gymnast who has routines can be renamed but not deleted.
- Organizers can move a gymnast to another team of the same competition, for example during setup. Once a gymnast has routines, the gymnast's team and gender can no longer be changed.

### 4.2 Participation Rules

- Every **man** may perform on **any men's apparatus**
- Every **woman** may perform on **any women's apparatus**
- There is **no fixed assignment** of gymnasts to apparatus

### 4.3 Routine Limits

For each:

```
Team × Apparatus
```

The apparatus is gender-specific (§3.1). Each team performs on each apparatus in exactly one rotation, given by the schedule (§3.2), so the rotation of every routine is always known.

- **0 routines** → allowed
- **1 routine** → allowed
- **2 routines** → allowed
- **3 routines** → allowed (maximum)
- Attempting a **4th routine must be blocked** by validation

In addition:

- A gymnast may perform **at most one routine per apparatus**. A second routine for the same gymnast on the same apparatus must be blocked by validation.

Scoring consequences:
- If 2 or more routines exist → the best 2 are counted
- If 1 routine exists → that score is counted
- If 0 routines exist → contributes 0 points for that apparatus

Routines are created **dynamically on score entry** by selecting a gymnast from the team members. They are not preconfigured.

---

## 5. Scoring Model

### 5.1 Score Components

Each routine has:

- Difficulty score (D)
- Execution score (E)
- Neutral deductions, entered as **one value** per routine

Input rules:
- All values are entered with **2 decimals** (3 decimals may be needed later; to be decided)
- An empty value counts as 0, since D, E and neutral deductions may all be 0; at least one of the three must be entered
- D ≥ 0
- 0 ≤ E ≤ 10
- Neutral deductions ≥ 0
- A total below 0 counts as 0

### 5.2 Live Calculation

- Total score is calculated as:

```
Total = D + E − Neutral
```

- Calculation is:
  - performed immediately in the frontend
  - recalculated on every value change
  - displayed read-only
- Purpose:
  - allow judges to immediately cross-check plausibility

The backend recomputes all totals independently for validation.

---

## 6. Apparatus State Model

### 6.1 Apparatus State (per Rotation)

In each rotation, every **apparatus in use** (part of a pair that a group is on) has exactly three states:

```
INACTIVE → OPEN → COMPLETED
```

Apparatus of idle pairs are not in use in that rotation and have no state.

#### INACTIVE
- The rotation has not yet started
- No scoring interaction is possible
- The apparatus is not visible to its judges panel

#### OPEN
- The rotation is ACTIVE
- The apparatus' judges panel may:
  - enter scores
  - edit scores
  - delete routines
  - mark the apparatus as completed, also with 0 routines
- An organizer may also mark an OPEN apparatus as completed in place of its judges panel

#### COMPLETED
- The judges panel (or an organizer in its place) has explicitly marked the apparatus as completed
- The judges panel may no longer enter, edit or delete scores on it

### 6.2 Re-opening Rules

- Re-opening is **only possible while the rotation is ACTIVE**
- Re-opening is performed **only by an organizer**
- Re-opening applies **only to a single apparatus** (women's or men's)
- Re-opening transitions:

```
COMPLETED → OPEN
```

- Re-opening has **no effect** on rotation state
- Re-opening is **not possible** once the rotation is COMPLETED

### 6.3 Apparatus Pair State (Derived)

An **apparatus pair** is considered COMPLETED in a rotation **iff**:

- its women's apparatus is COMPLETED **and**
- its men's apparatus is COMPLETED

The apparatus pair state is **derived** and has no independent transitions.

---

## 7. Competition & Rotation State Model

### 7.1 Competition States

```
SETUP → RUNNING → ARCHIVED
```

- **Creating a competition** (organizer action)
  - Allowed only when every other competition is ARCHIVED (§1); the new competition starts in SETUP
- **SETUP**
  - Organizers create teams, rotation groups and team members, and enter the judges of each judges panel; the system creates and assigns the judges panels and judges panel pairs (§2.2)
  - Teams can be added, moved between groups and deleted
- **Starting the competition** (organizer action)
  - Allowed only when there is at least one team, every team is in a rotation group, and every judges panel has at least one judge
  - Causes `SETUP → RUNNING` and starts the first rotation (§7.5)
- **RUNNING**
  - Teams, rotation groups, team-to-group assignments and panel assignments are locked; no teams can be added or deleted
  - Team members remain editable (§4.1)
- **Closing the competition** (organizer action)
  - Allowed only after the 4th rotation is COMPLETED and the final results are published (§9.1)
  - Causes `RUNNING → ARCHIVED`; the competition becomes read-only (§1)

### 7.2 Rotation States

```
PENDING → ACTIVE → COMPLETED
```

### 7.3 Definition of a Rotation

A **rotation** represents one competition phase in which **all rotation groups** perform routines on their currently assigned apparatus pairs. A competition has exactly **4 rotations**, run one after another.

In a single rotation:
- each rotation group is assigned exactly one apparatus pair, following the schedule (§3.2)
- different groups are on different apparatus pairs
- apparatus pairs without a group are idle
- judges panels score only the apparatus they are assigned to for the competition

### 7.4 Semantics

- **PENDING**
  - Rotation has not started
  - All its apparatus are INACTIVE

- **ACTIVE**
  - Rotation is in progress
  - Judges panels score their apparatus and mark them as completed

- **COMPLETED**
  - Rotation has been explicitly ended by an organizer
  - Rotation is strictly final and irreversible

### 7.5 Starting a Rotation

Rotations start automatically; there is no separate organizer action.

- The first rotation starts when the organizer starts the competition (§7.1)
- Each following rotation starts when the previous one is ended (§7.6)
- Starting a rotation causes `PENDING → ACTIVE` and sets all its apparatus in use to OPEN

### 7.6 Ending a Rotation (Organizer Action)

A rotation may be **ended only by an organizer**.

A rotation is **ready to end** when all apparatus pairs in use are COMPLETED:

```
For every rotation group G:
  apparatusPair(rotation, G) is COMPLETED
```

The organizer may end a rotation **only when** it is ready to end.

Ending a rotation causes:
- `ACTIVE → COMPLETED`
- publication of scores for that rotation, except for the 4th rotation (§9.1)
- permanent lock-out of judges panels for that rotation
- the start of the next rotation, unless it was the 4th (§7.5)

### 7.7 Irreversibility

Once a rotation enters the COMPLETED state:
- it can never return to ACTIVE
- none of its apparatus may be reopened
- only organizer changes to routines (§2.3) remain possible

---

## 8. Team Apparatus Result Calculation

For each **team** and **apparatus pair**:

### Step 1 – Collection per Apparatus
- For each of the pair's two apparatus (women and men), collect the team's scores
- These are at most **3 scores per apparatus**, keyed by:
  ```
  Team × Apparatus
  ```

### Step 2 – Selection
- Sort scores descending
- Select the **best 2** scores
- If fewer than 2 scores exist, sum what is available
- Among equal scores, the higher E score is better, then the higher D score; if those are equal too, the routine entered first is selected. This only decides which routines are marked as counting; the sum is the same

### Step 3 – Subtotals
- MenSubtotal = sum(best up to 2 men's scores)
- WomenSubtotal = sum(best up to 2 women's scores)

### Step 4 – Apparatus Pair Result

```
ApparatusPairResult = MenSubtotal + WomenSubtotal
```

Each apparatus pair result contributes **exactly once** to the team’s competition total.

---

## 9. Results

### 9.1 Publication

- Scores are **never published automatically**
- Scores of rotations 1 to 3 are published **only when the organizer ends the rotation**
- Scores of the 4th rotation are published **only when the organizer publishes the final results**, a separate action after the 4th rotation has ended. This keeps the final ranking secret until the award ceremony, while the judges panels are already locked. Publishing the final results also makes the best per apparatus public (§9.5)

After a rotation is ended:
- its results become visible to all users (rotations 1 to 3)
- judges panels are permanently locked for that rotation

Between the end of the 4th rotation and the final results, organizers can still correct routines (§2.3); the public views show the results up to rotation 3 and say that the final results follow.

After the final results are published, the organizer may close the competition, which archives it (§7.1).

### 9.2 Results Views (Must-Have)

The public views are based on the current results site
(https://saarturnier.tvigb.de/results_archive/resultsView.php?year=2026), with the improvements listed below.
Both views show published scores only.

**Rotation selector**
- Both views offer a selector for the published rotations
- The default is the **latest published rotation**; it is also the latest rotation that can be selected
- Both views show all published results **up to and including the selected rotation**

**Before the first publication**
- Both views show a notice that no results are published yet, with a link to the progress view (§9.3)

**Individual results**
- One section per team, headed by the team name, with one table per team
- Teams are ordered by their rank in the team ranking
- One row per gymnast
- One column per apparatus pair, in the fixed pair order (§3.1)
- The women come first, under a header row naming the women's apparatus of each pair; then a header row naming the men's apparatus, followed by the men. A team without women or without men has only the other section. Every cell belongs to the gymnast's own apparatus of that pair.
- Each cell shows **D, E, neutral deductions and Total**; an empty cell means the gymnast did not perform on that apparatus
- Scores that count towards the team result (the best 2 per apparatus) are visibly marked
- Each team shows its subtotal per apparatus pair, below the column of that pair; "–" if the team has not performed on that pair yet, up to the selected rotation
- Scores are shown with two decimals

**Apparatus filter**
- The individual results offer a filter for one apparatus pair; the default is all pairs
- With a filter, each team table shows only that pair's column, with both the women's and the men's section
- With a single pair shown (filter, or one pair at a time on phones), only gymnasts with a routine on that pair are listed; a team that has not performed on that pair up to the selected rotation shows one line instead of its table, naming the rotation in which it will

**Team ranking**
- Columns: rank, team, one subtotal per apparatus pair ("–" as in the individual results), and points (team total)
- Sorted by points; equal points share a rank (no tie-breaks for teams)
- Points are shown with two decimals
- No per-team progress column: progress is shown centrally (§9.3)

**Phones**
- Visitors mostly use phones. All public views fit the screen width without scrolling sideways; for example, the individual results may show one apparatus pair at a time there.

### 9.3 Competition Progress View

A single public view of where the competition stands. It also serves as the schedule.

- All rotations with their state (PENDING, ACTIVE, COMPLETED)
- For each rotation, which rotation group is on which apparatus pair, with the teams of that group
- For the active rotation, which apparatus pairs are already completed
- No scores are shown here; scores appear only through publication (§9.1)

### 9.4 Competition Selector & Archive

- The public views (§9.2, §9.3, §9.5) offer a selector for all competitions, labelled with name and date, when there is more than one competition
- The default is the competition that is not archived, once it has started (RUNNING). While it is still in setup, or if there is none, the default is the most recent archived competition; if there is no archived one either, the competition in setup
- Each competition has its own stable address, so that results can be linked
- For an archived competition, the views show its final state; the rotation selector works as in §9.2
- This replaces the current results archive (one page per year)

### 9.5 Best per Apparatus

- For each of the 8 apparatus, the gymnasts with the 3 best scores: place, name, team, D, E, neutral deductions and Total
- Ordered by Total; among equal Totals the higher E score is better, then the higher D score (as in §8). Gymnasts who are still equal share a place; every gymnast whose place is 3 or better is listed, so a list can have more than 3 entries
- Women's apparatus first, then men's, each in the fixed pair order (§3.1)
- Organizers see it at any time, with all scores entered so far, including the active rotation's unpublished ones
- The public sees it only once the final results are published (§9.1); before that, the public view says that it appears with the final results. It has no rotation selector

---

## 10. Offline & Real-Time Behavior

### Judges Tablets
- One device per judges panel
- Local buffering of score inputs
- Automatic retry when connectivity is restored
- A visible connection status, with a warning if the server has not been reached for about 10 seconds
- Every refresh tells the server that the tablet is online and how many scores wait in its buffer. A tablet counts as disconnected when it has not refreshed for about 15 seconds; organizers see this (§2.3)
- When a new rotation starts, the tablet says so and names the panel's apparatus and group, or that the panel has a break, until a judge confirms it

### Real-Time Updates
- Live propagation to **judges and organizers** of:
  - score changes
  - apparatus completion
  - rotation readiness (§7.6)
  - rotation completion, publication and the start of the next rotation
- The **public** sees scores only after publication (§9.1). The public views always show the current state of the published scores. This includes organizer corrections to earlier rotations, which appear with the next refresh like any other change.
- Until the competition is archived, the public views say which rotation is running (its results appear once it ends) and when the page last reached the server. After about 30 seconds without contact they say that the results may not be current. An archived competition no longer changes, so its views do not refresh.
- Organizer pages also say when they last reached the server, with the same warning. The warning stays in view while scrolling.
- Polling is sufficient. Target refresh intervals:
  - judges: every 3–5 seconds
  - organizers: every 2 seconds
  - public: every 5–10 seconds

---

## 11. Non-Goals (Explicitly Out of Scope)

- Multiple concurrent competitions
- Individual judge attribution
- Score history, versioning or data provenance (who changed what, when)
- Generic, configurable gymnastics rules engine
- Tie-break rules for teams (equal team totals share a rank); tie-breaks between gymnasts exist only as described in §8 and §9.5

Possible future features (not part of this specification):
- Team self-registration, where one representative of a team creates the team and registers its team members
- Copying teams, team members or judges panels from an earlier competition
- CSV import of team members (the file format is still to be specified)
- Results export: results as CSV and a print view of the results
- Top scorer per competition: the best individual gymnast of a competition (how this is determined is still to be specified)
- Import of earlier results: the competitions from 2015 (the first saarTURNier) onwards, from an export of the previous system's database, so that the archive (§9.4) covers all years (the export format is still to be specified)

---

## 12. Test Competition Walkthrough

A complete competition must run through these steps without errors. This serves as the end-to-end acceptance test.
It uses 2 rotation groups, so that idle apparatus pairs are covered.

1. Create a competition with 2 rotation groups and several teams; the teams are distributed to the groups automatically, and the organizer moves one team manually
2. Enter the team members by hand
3. The system has created 2 judges panel pairs with 4 logins: one covers Floor and Bars, the other Vault and Beam / Parallel Bars, and the route of each through the rotations is shown. Starting is rejected while a panel has no judge; the organizer enters the judges and prints the logins
4. The organizer starts the competition; rotation 1 becomes ACTIVE, and adding a team is now rejected
5. Judges see the teams and gymnasts of their group at the apparatus their judges panel pair covers in this rotation
6. Judges enter 3 routines for one team on one apparatus; a 4th routine is rejected, and so are a second routine for the same gymnast on the same apparatus and an invalid value (for example E above 10)
7. A judge deletes a wrong routine and enters it again for the right gymnast
8. Judges mark their apparatus as completed, one of them with 0 routines; the organizer reopens one apparatus and it is completed again
9. The organizer edits a score
10. Before the rotation ends, the public views show none of its scores, while the progress view shows which apparatus pairs are completed
11. The organizer ends rotation 1; its scores are published and shown by default, the counting scores are marked, the best 2 per apparatus count in the team ranking, and rotation 2 starts automatically; the judges panel pairs follow their routes (with 2 groups, one moves from Floor to Bars, the other stays on Vault for the next group)
12. A judge tries to enter or edit a score for rotation 1; this is rejected
13. The organizer adds a routine to rotation 1 after it has ended; the public views show the correction with the next refresh
14. The organizer adds a late substitute to a team's members; deleting a gymnast who has routines is rejected, renaming works
15. Rotations 2 to 4 run the same way; the rotation selector shows the results up to the selected rotation and offers no rotation beyond the latest published one. After rotation 4 is ended, the public views still show rotation 3 and no best per apparatus, and closing is rejected; then the organizer publishes the final results, and rotation 4 and the best per apparatus become public
16. After the final results are published, the organizer closes the competition, and it becomes read-only; the judges panel logins no longer grant access
17. The organizer creates the next competition with a new date; creating it before the previous one was closed would have been rejected. While the new competition is in setup, the public views still default to the archived one and offer the new one in the competition selector

---

## 13. Document Status

This document is the binding baseline. Changes are recorded in the changelog at the top.

End of document.
