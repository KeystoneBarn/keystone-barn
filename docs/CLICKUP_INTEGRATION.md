# Keystone Barn site — brief for ClickUp Brain

Updated 2026-09-28. Give this to Brain whenever it (a) edits the ClickUp lists
below, or (b) produces a new version of the Keystone Barn Resources app.

**The short version:** keystone-barn.onrender.com reads most of its content
**live from ClickUp through the ClickUp API**, every 5–15 minutes. Editing a
task in ClickUp *is* how the site gets updated — no code, no deploy. That only
works while the lists keep the shapes described in Part 1. Rename a field,
change a naming pattern, or move data into a different field, and that part
of the site quietly goes blank or stale.

---

## Part 1 — ClickUp conventions the site depends on

The backend finds fields by their **field ID**, not their name, so renaming a
field's label is safe. Deleting and re-creating a field (new ID) is not. Adding
new dropdown options or labels is always safe — the site picks them up.

### 🧴 Products (list 901715740303) → Products tab

| Site shows | Comes from |
|---|---|
| Product name | Task name |
| Category chip / filter | `Category` dropdown |
| Verdict badge (Barn Favorite, Proven…) | `Verdict` dropdown |
| "Where it lives" | `Storage` dropdown (`Out of Stock` = hidden shelf) |
| "Indicated For" filter + "Reach for it when" | `Indicated For` labels (see mapping below) |
| "What it's for" | **First paragraph** of the description |
| Directions | `Directions` field, else the rest of the description |
| Barn notes / red warning box | Everything under a `## Notes` heading in the description. Words like "call the vet", "do not", "never", "escalate" turn it into the red box |
| Rx pill | Description contains "prescription required" / "Rx only" / "vet-administered only" |
| Trial pill | `Experiment` checkbox |
| Retired (hidden by default) | Any status other than `active` |
| Photo | First image attachment |

Indicated For labels are grouped into 14 site buttons (`SX_GROUP_OF` in
`src/data.js`): e.g. Thrush / Hoof Abscess / Sore Hooves → **Hoof Issues**;
Itchy / Allergies → **Itching / Allergies**. A brand-new label is saved on
the product, but it gets no Products button until
Claude Code adds it to that map (ask when you create one).
Cushings, Insulin Resistance, EPM, Coat, Mane/Tail and Worms intentionally
have no button.

### 🚜 Tack & Equipment (list 901716108644) → Equipment tab

One `active` task per machine with `Item Type` = `Equipment`. The site is
public, so it shows **only** what's under a top-level `# Staff Guide` heading in
the description (up to the next `# ` heading). Keep costs, orders and repair
notes outside it. No Staff Guide = the machine isn't on the site.

- Text right under `# Staff Guide` = the intro. `## ` = a section, `### ` = a card in it.
- A `## ` title with "setting" in it turns its `### ` cards into tap-to-pick buttons.
- A `## ` title with "rule", "safety", "stop" or "never" in it is a red box.
- Drag setting rows: `- **S-tines:** Back and shallow, ½ to 1 inch`. Say back or
  forward, and deep or shallow, and the site draws the little tine picture.

### 🐴 Horse Health Log (list 901715510360) → Board, Horses, Feed Buckets

Set the **`🐾 Animal dropdown`** on every task — it's how the site knows
which horse a task belongs to (weights and labs also fall back to a name
starting `Horse:` / `Horse weight:`). What each part of the site reads:

| Site feature | Which tasks | What must be true |
|---|---|---|
| **Board → Coming Up** | Any open task with a **due date** in the next 4 weeks | Due date = the day it happens. One task per dose/visit (e.g. one "Tammy: IM Prascend" per date). Closing it removes it. Name as `Horse: what` |
| **Board → Watch List** | Any open task with the **`Alert`** dropdown set (Mild/Moderate/Severe) | Clear Alert or close the task to drop it |
| **Feed Buckets** AM/PM | Note Type `🌾Feed`, status **`in progress`** | `Product` dropdown + `Value` + `Unit` + `🪣 AM/PM` all set |
| **Feed Buckets** oral meds | Note Type `💊Treatment`, status **`in progress`**, with **`🪣 AM/PM` set** | `Product` + `Value` + `Unit`. AM/PM is what marks it as a bucket med: injection/shockwave series leave it blank and stay off the bucket |
| Active med courses | Same, plus a **due date** (the last day) on the task | Start → due = the course window. A start date alone (e.g. when daily Prascend began) keeps it a daily med. Log each dose given as a **completed subtask** (with a due date = the day given, and `Value`/`Unit` if the dose varies); the site shows doses logged and the last one. Closing the parent removes the course |
| **Hay** (Feed Buckets + stall cards) | Each horse's most recent `⚖️Weight` entry | Hay/day, weekly total and bale counts recompute from it at 2% BW |
| **Horses → profile** | One task per horse named exactly **`<Horse>: Profile`**, Note Type `📋Other` (status can be complete) | Description is a bullet list of `**Label:** value` lines — see below |
| **Horses → weight chart** | Note Type `⚖️Weight` | `Value` = lb (or the number in the name, e.g. `Avelin weight: 990 lb`). **Due date = weigh-in date** |
| **Horses → endocrine labs** | Note Type `🩸Labs`, one task per test, named `<Horse>: Insulin`, `<Horse>: ACTH (post-TRH)`, `<Horse>: ACTH (pre-TRH)`, `<Horse>: T4 (Thyroxine)`, `<Horse>: Leptin` | `Value` = the result; due date = draw date; description has `**Result:** 68.78 µIU/mL`, `**Reference range:** 10-40 µIU/mL`, and `⚠️ **HIGH**` / `**LOW**` when out of range (that flag turns the number red) |

**Profile task format** (labels are read literally; add new ones freely, they
come through as-is):

```
## Horse Profile
*   **Barn Name:** Qu
*   **Registered Name:** Qumano Van De Breemeersen
*   **DOB:** 2016-05-13            ← YYYY-MM-DD; the site computes age from it
*   **Sex:** Gelding
*   **Breed:** Belgian Warmblood (BWP)
*   **Color:** Dark Bay
*   **Height:** 17.2h
*   **Lives In:** Paddock 1        ← drives "Everyone home" on the Paddocks tab
*   **Eats At:** Paddock           ← drives the Eats At map (Stall 1–4, N Porch, S Porch, or Paddock/Outside)
*   **Conditions:** Low T4, DSLD   ← comma-separated tags on the card ("None" = no tags)
*   **Hay:** Free choice, 2% BW
*   **Note:** Lesson horse
```

Place names the maps understand: `Paddock 1`–`Paddock 4`, `Stall 1`–`Stall 4`,
`N Porch`, `S Porch`, `Track 1`–`Track 3`, `Obstacle Pasture`, `Hill Pasture`,
`Pond Pasture`, `Outdoor Arena`, `Round Pen`.

### ✅ Tasks tab (Health Log + Experiments workouts + Training Log) → Tasks

The barn's daily to-do list by horse (replaces EquineM Tasks). Checked every
~5 minutes. Views: Week (horses × days, with a red ◀ n when a horse has
one-off jobs left undone from before that week), Day, By horse, Approve.

**🐴 Horse Health Log — health care only:**

| Site shows | Comes from |
|---|---|
| A task on one day | Any task with a **due date** only (`Chiro: Herd`, `Hugo: IV Legend loading dose 2 of 4`) |
| A task on **every day** of a course | A top-level task with **start AND due date** (`Qu: Stall rest & wrapped`, `Qu: Banamine paste … daily`) |
| Each dose of a series | A parent **named "… series"** with dated subtasks (`Ulyssa: Adequan series` → `Dose 1…7`): the parent is hidden, each subtask is a task on its date |
| Jobs inside a course | Dated subtasks of any other parent are their own tasks too (`Qu: Stall rest & wrapped` every day, plus its `Qu: Change wrap` subtasks on their days) |
| Which horse row | `🐾 Animal` dropdown; if blank, horse names found in the task name (`Farrier: Hugo, Qu & Ratatouille`). No horse → the "Barn" row (one-off barn chores go here) |
| Color | Note Type: 💊Treatment / 💉Injection / 🥼Surgery = Treatment, 💉Vaccination, 🪱Dewormer, 🧲Farrier; everything else = Care & appointments |
| Instructions (Day view) | The task description, line by line (links and "From …" lines dropped) |
| Left off | 👀Observation, 😎Behavior, 🤒Illness, 🤕Injury, 🌸In Heat, 🌾Feed, 🌾Hay, 🩸Labs, ❤️‍🩹Vitals, 🏠Environmental, ⚖️Weight, and anything with **🪣 AM/PM** set (that's in the feed bucket) |

**🧬 Experiments:** the dated pole-work workout subtasks (purple, "Pole work").

**🏇 Training Log (All Horses)** (list 901717915141, in 🐴 Horses): rides,
driving, lunging, groundwork, trail, strength — anything that isn't health
care, kept out of the Health Log. One task per session named
`<Horse>: <Activity>`, 🐾 Animal set (it's a folder field, shared with the
Health Log, so the two can be compared by horse and date), due date = the
day. An **open** task with a due date is a planned session (recurring is
fine) and shows up to be checked off; "Log a session" on the site creates a
completed one with `**Minutes:** n`, the notes, and who logged it.

**Nothing staff do changes ClickUp until Meghann approves it.** Ticking a
box (with an optional note) or logging a session is saved in the site's own
database as *awaiting approval* and shows on the site straight away. On the
**Approve** view (PIN = `APPROVER_PIN` env var on Render; without it nothing
can be approved) each one shows who, what, which day and the note, with
Approve / Reject / Approve all. On approval:

* one-day task (Health Log, Experiments, Training) → set to `complete`,
  plus a comment "Checked off on the Keystone Barn site by <name>. Note: …".
  A pole-work workout also gets a `M/D: Hugo W1 Even Walk done (Sydney). <note>`
  comment on its experiment task, which the Experiments tab shows in the
  session log.
* a day of a daily course → a **comment** on the course
  (`✓ Oct 20, 2026 — done by Sydney.` + note), not a new subtask. (A dated
  subtask you add under a course shows as its own task instead.)
* logged session → a completed task in the 🏇 Training Log.

**Exception, no approval (Meghann, 2026-12-23):** ticks in "The horses' week", and walks
on "Today at the barn", go to the 🏇 Training Log by themselves about 10 minutes later
(`backend/training_log.py`). It reads the log first and links to an entry that's already
there. Their text ends "Not checked against the barn board yet. (site tick …)"; the weekly
barn board verifies them. `TRAINING_AUTOLOG=0` switches it off. The Health Log is never
written this way.

Unticking an approved item (also approved by you) reopens the task or deletes
the site's own comment.

### 🗒️ Whiteboard tab → the barn whiteboard, digital

Same items, same approval queue as the Tasks tab, drawn like the whiteboard
in the barn: Herd/Barn + one column per horse (board order), Sun–Sat, and
four boxes per horse per day — red Rides, green Ground, blue Body (Training
Log sessions sorted by name: ride/lesson/trainer/trail → Rides; red light,
Bemer, groom, bath → Body; everything else, plus pole-work workouts →
Ground) and orange Health (everything due from the Health Log).
Tapping an empty Rides/Ground/Body box opens "Log a session" for that horse
and day. Optional lines on each horse's `<Horse>: Profile` task feed the top
of the board:

* `**Board Note:** …` → the line on the horse's card (age, latest scale
  weight, paddock and active treatments fill in on their own)
* `**Goal:** Side passing` → the goal row (otherwise the horse's newest
  experiment is shown)
* `**Weekly Plan:** 3 Ride, 2 Ground, 1 Body` → the "this week" dots

The side panel is the Board tab's sticky notes (squawks, shopping).

### 🚨 Protocols (list 901717326306) → Products page, when a symptom button is tapped

One task per symptom group, shown above that group's products (this replaced
the old Symptoms tab). Checked every ~10 minutes.

| Site shows | Comes from |
|---|---|
| Which button it belongs to | `Symptom Group` dropdown (same 14 groups as the Indicated For buttons) |
| Red/amber/green badge | `Severity` dropdown: Emergency / Urgent / Progressive |
| "When to call the vet" red box | `Vet Threshold` text field |
| Infographic | The task's **first image attachment** (replace the image to change it; the old bundled graphic is used if there's none) |
| Italic lead line | `## Summary` section |
| Try first → Step 2 → Last resort ladder | `## Try First`, `## Step 2`, `## Last Resort` sections. Each bullet starts with the product name **exactly as spelled in 🧴 Products**, then a colon, e.g. `Cetirizine Hydrochloride 10mg: 10 tablets twice daily…` — that makes it a tappable product. Bullets that don't start with a product name (e.g. `Environmental management: …`) show as plain text |
| Everything else | Any other `## Heading` section, in order: bullets, numbered steps or paragraphs. A heading starting `Do NOT` is drawn as a red box; one containing `History` is collapsed |

Only `**bold**` and `_italic_` formatting is kept. Groups with no task yet
show the site's older built-in notes for those symptoms.

### 🧬 Experiments (list 901715740404) → Experiments tab

Status **`active`** = running. `Hypothesis`, `Target Symptom` and `🐾 Animal`
fields plus the task's start/due dates are shown. Horses on the same protocol
are separate tasks with **identical Target Symptom text** — that shared text
is what groups them into one program card.

### 🧢 Tack Board (list 901717141323) → Tack Board tab

Checked every ~5 minutes.

| Site shows | Comes from |
|---|---|
| One card per horse | A **top-level task named with the horse's barn name**, status `active` |
| Bit | Horse task's `Bit` dropdown |
| Chest/breast collar badge | Horse task's `Breast Collar` dropdown (`None` = no badge) |
| Boots | Horse task's `Boots` dropdown (`None` = hidden) |
| Fit Notes box | Horse task's `Fit Notes` field |
| Saddle rows | **Subtasks** of the horse task, named `<Horse>: <saddle> (optional note)`, status `active`. The name after the colon is what's shown; anything in trailing parentheses becomes the italic note, together with the subtask's own `Fit Notes` |
| Saddle order + rank label | Subtask `Preference Rank` (1st → 2nd → 3rd → Alt; unranked go last) |
| Pad | Subtask `Pad` dropdown (`None` = hidden), else the horse task's `Pad` |
| Saddle swatch color | Subtask `Saddle` dropdown |

Setting a saddle subtask to `retired` or `completed` drops it off the site;
doing that to a horse task hides the whole card. New saddles, pads and bits
can be added as dropdown options freely.

### 📇 Animal Service Providers doc → Board "Who to Call" + Horses footer

Doc page `274d8-24577 / 274d8-20897`, checked every ~15 minutes. Keep its
shape: `## Role` heading, then a **bold name** line per contact (text after
it in parentheses becomes a note), then bullets: the phone number on its own
bullet, a `Dr. …` bullet for the person, address, link, anything else as a
note. Several bold names under one heading (like Emergency) are separate
contacts. The Horses footer shows the `Equine Vet` and `Farrier` entries.

### Not live (still edited in code)

The older built-in symptom notes (`SYMPTOMS` in `src/data.js`), used only
for symptom groups that don't have a 🚨 Protocols task yet; the bundled copy
of the "🚨 Barn Protocols" doc (`src/protocols/`), used only if the Protocols
list can't be reached; map layouts; the pole-work day-by-day grid; the
`metabolic` flag on hay (context only).

### Written by the site itself (not ClickUp)

The shared Paddocks board (who's where) and the Board's team sticky notes are
saved by the site's own backend so staff can use them without a ClickUp
account. Don't try to mirror them into ClickUp.

---

## Part 2 — if Brain produces app code

The app is **Vite + React**, served with its API from one Render service at
`https://keystone-barn.onrender.com`. Claude Code maintains it in the
`KeystoneBarn/keystone-barn` repo; pushes to `main` deploy automatically.

**Do not:**

1. **Bake live data back into the bundle.** Products, feed buckets, protocols,
   experiments, the Board, horse profiles/weights/labs and the Tack Board all come from the API
   below. `src/data.js` / `bucketData.js` keep an *offline fallback* copy only.
2. **Call anything external.** The only allowed `fetch` is same-origin
   `/api/*` (relative URLs). No third-party APIs, CDNs, analytics, or
   ClickUp calls from the browser — the ClickUp token lives on the server.
3. **Use `localStorage` as the source of truth** for the Paddocks board or
   notes — they're shared between staff phones via the API.
4. Touch `Dockerfile`, `backend/`, or `render.yaml`.

**Endpoints the app uses** (all JSON, same origin):

| Endpoint | What |
|---|---|
| `GET /api/products` | `{ live, products: [{ id, n, c, v, loc, d, dose, note, warn, rx, exp, url, sx[], retired, img }] }` |
| `GET /api/feeding` | `{ live, by_horse: { Horse: { am: [...], pm: [...], meds: [{ when, product, qty, unit, amount, task_id, course, doses_given, last_dose }] } }, active_task_ids[] }` |
| `GET /api/experiments` | live experiment programs |
| `GET /api/protocols` | `{ live, protocols: { "Colic": { severity, vet, summary, img, ladder: [{tier, label, items[]}], sections: [{title, blocks}] } } }` |
| `GET /api/tasks` | `{ live, today, horses[], activities[], pending_count, approvals_enabled, items: [{ key, date, horses[], title, kind, type, note[], done, done_by, mode, pending }] }` |
| `POST /api/tasks/check` | `{ key, done, by, note }` → queued for approval |
| `POST /api/training/log` | `{ horse, activity, date, minutes, note, by }` → queued for approval |
| `GET /api/approvals`, `POST /api/approvals/{id}/approve\|reject` | header `X-Approver-Pin`; approve writes to ClickUp |
| `GET /api/board` | `{ upcoming: [{ horse, title, due }], watch: [{ horse, title, alert }], weather: { date, low, high, precip_in, precip_pct, is_today } }` (weather from the 🌤️ Daily Wx Log) |
| `GET /api/horses` | `{ horses: { Horse: { profile: {Label: value}, weights: [{date, lb}], labs: [{test, value, unit, ref, flag, date}] } } }` |
| `GET /api/contacts` | `{ live, contacts: [{ role, name, person, phone, detail, address, url }] }` |
| `GET /api/tack` | `{ live, horses: [{ horse, bit, breast_collar, boots, pad, notes, url, saddles: [{ label, saddle, color, pad, rank, note, url }] }], blankets: [{ id, name, brand, size, horses[], fill_g, neck, waterproof, low_f, high_f, notes }] }` (blankets from 🚜 Tack & Equipment) |
| `GET/PUT /api/locations` | shared Paddocks board: `{ assignments: { Horse: "pad-2" \| "zone-Stall 1" \| … } }` |
| `GET/POST/DELETE /api/board/notes` | Board sticky notes |

Every live endpoint returns `live: false` (or empty) if ClickUp is
unreachable; the app then shows its bundled fallback rather than a blank page.

**Deliverable** if you do produce code: a zip of the changed `src/` files and
a one-paragraph changelog. Claude Code merges it by hand, so describe intent
("add a Hay column to the stall card") as much as code.
