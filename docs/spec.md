# saarTURNier System – Specification (v1.6)

## Purpose

This document defines the **binding specification** for the saarTURNier System.
It captures domain rules, state models, workflows, roles, aggregation logic and the
required views with enough precision for implementation.

This document prescribes **no frameworks or code**, only behaviour and architectural intent.

### Changelog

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

- Exactly **one active competition** at a time
- Archived competitions are **read-only via UI**
- Corrections to archived data require **direct database changes**
- No score versioning is required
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
- Athletes and visitors are the same role
- Views must be usable on phones, tablets and desktops

### 2.2 Judges Panels
- One login **per judges panel** (no individual judge identities)
- One tablet per judges panel
- A judges panel is either a **women's panel** or a **men's panel** and scores only apparatus of its gender

#### Fairness & Assignment Invariant (Critical)

**Core rule: all gymnasts performing on an apparatus are scored by the same judges.**
This holds across all rotation groups and all rotations of the competition, so that
every score on an apparatus is comparable.

This leads to the assignment rules:

- Each gender-specific apparatus is assigned **exactly one judges panel** for the entire competition.
  No other panel may ever score that apparatus.
- A judges panel **may be assigned several apparatus**, as long as the core rule holds.
- A judges panel must never score more than one apparatus **within the same rotation**.
  Apparatus that are in use in the same rotation therefore need different panels.
  (With 4 rotation groups, all apparatus are in use in every rotation, so every apparatus needs its own panel.
  With fewer groups, one panel can cover apparatus that are never in use at the same time.)
- Assignments are fixed during competition setup and are validated against these rules.

- Women's and men's judges panels score independently according to their respective rules.

- Judges panels may:
  - enter scores for their gender
  - edit scores for their gender
  - delete routines for their gender (for example a score entered for the wrong gymnast)
  - mark **their side** of an apparatus pair as completed
- Entering, editing and deleting is possible only while the panel side is OPEN (§6.1)
- Judges panels are strictly constrained by rotation and apparatus state

#### Judges Panel View
- The judge sees the teams of the rotation group currently at their apparatus, with the gymnasts of the panel's gender
- To enter a score, the judge **selects a gymnast** from the roster; names are never typed in
- Recommended layout: a **team view** showing all gymnasts of one team at once, where the score is entered for the gymnast currently performing
- For each team, the view shows how many routines have been entered on this apparatus (for example "2 of 3")
- The view shows the connection status (§10)

### 2.3 Organizers
- Full control role
- May:
  - edit scores **at any time**, regardless of rotation or apparatus state
  - reopen a **judges panel side** within an ACTIVE rotation
  - end rotations explicitly
  - publish results implicitly by ending a rotation
  - close competitions
- Organizer score edits **never change rotation state**

#### Competition Setup
- Create the competition, teams and rotation groups, and assign teams to groups
- Manage team rosters (gymnasts with name and gender):
  - by hand in the system, **and**
  - by **CSV import** (the file format will be specified later)
- Create judges panels with their login, and reset a panel's password
- Assign judges panels to apparatus (enforcing the fairness invariant)
- A team can be deleted only while it has no scores

#### During the Competition
- Change rosters while the competition is running (for example add a late substitute or fix a name). Only organizers can do this.
- See an overview of all scores, filterable by rotation and apparatus; organizer score edits are made there

#### Results Export
- Export results as CSV
- Print view of the results

---

## 3. Competition Structure

### 3.1 Apparatus Pairs (Fixed)

1. Floor (Men & Women)
2. Vault (Men & Women)
3. Bars  
   - Women: Uneven Bars  
   - Men: Horizontal Bar
4. Beam / Parallel Bars  
   - Women: Balance Beam  
   - Men: Parallel Bars

### 3.2 Rotation Groups

- 1 to 4 rotation groups
- Teams are evenly distributed across groups
- In each rotation, every group is assigned exactly **one apparatus pair**
- Groups rotate through apparatus pairs in a fixed order

---

## 4. Teams, Gymnasts & Routines

### 4.1 Teams & Rosters

- Each team has a **roster** of gymnasts. A gymnast has a name, a gender and belongs to exactly one team.
- Rosters are set up **before the competition** by organizers, by hand or by CSV import (§2.3; the format will be specified later).
- Organizers may change rosters during the competition (§2.3).

### 4.2 Participation Rules

- Every **male gymnast** may perform on **any male apparatus**
- Every **female gymnast** may perform on **any female apparatus**
- There is **no fixed assignment** of gymnasts to apparatus

### 4.3 Routine Limits

For each:

```
Team × Rotation × Apparatus × Gender
```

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
- If 0 routines exist → contributes 0 points for that gender/apparatus

Routines are created **dynamically on score entry** by selecting a gymnast from the roster. They are not preconfigured.

---

## 5. Scoring Model

### 5.1 Score Components

- Difficulty score (D)
- Execution score (E)
- Neutral deductions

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

## 6. Apparatus & Judges Panel State Model

### 6.1 Judges Panel Side State

Each **judges panel side** (men or women, per rotation group and rotation) has exactly three states:

```
INACTIVE → OPEN → COMPLETED
```

#### INACTIVE
- The corresponding rotation has not yet started
- No scoring interaction is possible
- Panel side is not visible to judges

#### OPEN
- The rotation is ACTIVE
- Judges panel side may:
  - enter scores
  - edit scores
  - delete routines
  - mark itself as completed

#### COMPLETED
- Judges panel side has been explicitly marked complete
- Judges panel side may no longer enter, edit or delete scores

### 6.2 Re-opening Rules (Judges Panel Side)

- Re-opening is **only possible while the rotation is ACTIVE**
- Re-opening is performed **only by an organizer**
- Re-opening applies **only to a single judges panel side** (men or women)
- Re-opening transitions:

```
COMPLETED → OPEN
```

- Re-opening has **no effect** on rotation state
- Re-opening is **not possible** once the rotation is COMPLETED

---

### 6.3 Apparatus Pair State (Derived)

An **apparatus pair** is considered COMPLETED **iff**:

- the women’s judges panel side is COMPLETED **and**
- the men’s judges panel side is COMPLETED

The apparatus pair state is **derived** and has no independent transitions.

---

## 7. Rotation State Model

### 7.1 States

```
PENDING → ACTIVE → COMPLETED
```

### 7.2 Definition of a Rotation

A **rotation** represents one competition phase in which **all rotation groups** perform routines on their currently assigned apparatus pairs.

In a single rotation:
- each rotation group is assigned exactly one apparatus pair
- different groups are on different apparatus pairs
- judges panels score only the apparatus they are assigned to for the competition

### 7.3 Semantics

- **PENDING**
  - Rotation has not started
  - All judges panel sides are INACTIVE

- **ACTIVE**
  - Rotation is in progress
  - Judges panels score and complete their assigned apparatus sides

- **COMPLETED**
  - Rotation has been explicitly ended by an organizer
  - Rotation is strictly final and irreversible

### 7.4 Ending a Rotation (Organizer Action)

A rotation may be **ended only by an organizer**.

The organizer may end a rotation **only when**:

```
For every rotation group G:
  apparatusPair(rotation, G) is COMPLETED
```

Ending a rotation causes:
- `ACTIVE → COMPLETED`
- publication of scores for that rotation
- permanent lock-out of judges panels for that rotation

### 7.5 Irreversibility

Once a rotation enters the COMPLETED state:
- it can never return to ACTIVE
- no judges panel side may be reopened
- only organizer score edits remain possible

---

## 8. Team Apparatus Result Calculation

For each **team** and **apparatus pair**:

### Step 1 – Gender-Specific Collection
- Collect up to **3 scores per gender**
- Scores belong to:
  ```
  Team × Rotation × Apparatus × Gender
  ```

### Step 2 – Selection
- Sort scores descending
- Select the **best 2** scores
- If fewer than 2 scores exist, sum what is available

### Step 3 – Subtotals
- MenSubtotal = sum(best up to 2 men scores)
- WomenSubtotal = sum(best up to 2 women scores)

### Step 4 – Apparatus Pair Result

```
ApparatusPairResult = MenSubtotal + WomenSubtotal
```

Each apparatus pair result contributes **exactly once** to the team’s competition total.

---

## 9. Results

### 9.1 Publication

- Scores are **never published automatically**
- Scores for a rotation are published **only when the organizer ends the rotation**
- This rule applies uniformly to **all rotations**, including the final one

After a rotation is ended:
- results become visible to all users
- judges panels are permanently locked for that rotation

After the final rotation:
- the competition may be closed by the organizer
- the competition becomes archived

### 9.2 Results Views (Must-Have)

The public views are based on the current results site
(https://saarturnier.tvigb.de/results_archive/resultsView.php?year=2026), with the improvements listed below.
Both views show published scores only.

**Rotation selector**
- Both views offer a selector for the published rotations
- The default is the **current rotation**, meaning the most recently published one
- Individual results show the routines of the selected rotation
- The team ranking shows the standings after the selected rotation, i.e. all published results up to and including it

**Individual results**
- One section per team, headed by the team name, with one table per team
- Teams are ordered by their rank in the team ranking
- One row per gymnast
- One column per apparatus, in this order: Floor, Vault, Parallel Bars, Horizontal Bar, Uneven Bars, Balance Beam
- Each cell shows **D, E, neutral deductions and Total**; an empty cell means the gymnast did not perform on that apparatus
- Scores that count towards the team result (the best 2 per gender and apparatus) are visibly marked
- Each team shows its subtotal per apparatus pair
- Scores are shown with two decimals

**Team ranking**
- Columns: rank, team, one subtotal per apparatus pair, and points (team total)
- Sorted by points; equal points share a rank (no tie-breaks)
- Points are shown with two decimals
- No per-team progress column: progress is shown centrally (§9.3)

### 9.3 Competition Progress View

A single public view of where the competition stands. It also serves as the schedule.

- All rotations with their state (PENDING, ACTIVE, COMPLETED)
- For each rotation, which rotation group is on which apparatus pair
- For the active rotation, which apparatus pairs are already completed
- No scores are shown here; scores appear only through publication (§9.1)

---

## 10. Offline & Real-Time Behavior

### Judges Tablets
- One device per judges panel
- Local buffering of score inputs
- Automatic retry when connectivity is restored
- A visible connection status, with a warning if the server has not been reached for about 10 seconds

### Real-Time Updates
- Live propagation of:
  - score changes
  - judges panel side completion
  - rotation readiness
  - rotation completion and publication
- Polling is sufficient. Target refresh intervals:
  - judges: every 3–5 seconds
  - organizers: every 2 seconds
  - public: every 5–10 seconds

---

## 11. Non-Goals (Explicitly Out of Scope)

- Multiple concurrent competitions
- Individual judge attribution
- Score history or versioning UI
- Generic, configurable gymnastics rules engine
- Tie-break rules (shared ranks only)

Possible future feature (not part of this specification):
- Team self-registration, where one representative of a team creates the team and its roster

---

## 12. Test Competition Walkthrough

A complete competition must run through these steps without errors. This serves as the end-to-end acceptance test.

1. Create a competition, teams and rotation groups; import a roster by CSV and add one gymnast by hand
2. Assign judges panels to apparatus; an assignment that violates the fairness invariant is rejected
3. Start the first rotation (PENDING → ACTIVE); judges see the teams and gymnasts of their group
4. Judges enter 3 routines for one team on one apparatus; a 4th routine is rejected, and so is a second routine for the same gymnast on the same apparatus
5. A judge deletes a wrong routine and enters it again for the right gymnast
6. Judges mark their sides as completed; the organizer reopens one side and it is completed again
7. The organizer edits a score
8. Before the rotation ends, the public views show none of its scores, while the progress view shows which apparatus pairs are completed
9. The organizer ends the rotation (ACTIVE → COMPLETED); its scores are published and shown by default, the counting scores are marked, and the best 2 per gender count in the team ranking
10. A judge tries to enter or edit a score for the ended rotation; this is rejected
11. The organizer adds a late substitute to a roster while the competition is running
12. After the final rotation, the organizer closes the competition, and it becomes read-only

---

## 13. Planning Status

This document is the binding baseline. Changes are recorded in the changelog at the top.

End of document.
