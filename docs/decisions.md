# Decision log

Every project decision goes here, newest at the bottom. Each entry says what
we decided, why, and what follows from it. If a decision is reversed, add a
new entry that supersedes the old one rather than editing history.

Statuses: **Accepted** (decided), **Open** (being discussed, not decided yet),
**Superseded** (replaced by a later entry).

---

## D1. Project conventions
- **Date:** 2026-10-20
- **Status:** Accepted
- **Decision:** Python is managed with uv. All code has tests. Python uses
  Google-style docstrings. The frontend is React.
- **Details:** See [CLAUDE.md](../CLAUDE.md).

## D2. Main stations are the stations named "Hbf" or "Hauptbahnhof"
- **Date:** 2026-10-20
- **Status:** Accepted
- **Context:** We pull all stations from the StaDa API (`station-data/v2`)
  and need a manageable set to start with.
- **Decision:** A station is a main station if its name contains `Hbf` or
  `Hauptbahnhof`. The second check exists because StaDa spells Berlin's
  station out in full ("Berlin Hauptbahnhof"); it is the only such station.
- **Consequences:** 134 main stations (`clean_stations.py`).

## D3. City populations come from Wikidata, matched on the municipality key
- **Date:** 2026-10-20
- **Status:** Accepted
- **Context:** We want to rank stations by how big their city is.
- **Decision:** Look up populations on Wikidata (free, no API key). Match on
  the official German municipality key (Amtlicher Gemeindeschlüssel), which
  StaDa provides as `municipalityCode`. Fall back to the city name when the
  key doesn't match. Where Wikidata has several figures, use the most recent.
- **Why:** Matching on the key avoids name mismatches such as "Oldenburg (Oldb)"
  vs "Oldenburg". The name fallback covers keys that changed: Hanau got a new
  key when it became a district-free city on 2026-01-01, and StaDa still has
  the old one.
- **Consequences:** All 133 municipalities matched (`city_populations.py`).

## D4. Start with the main stations of the 60 largest cities
- **Date:** 2026-10-20
- **Status:** Accepted
- **Decision:** Keep the 60 most populous cities. A city with more than one
  main station keeps all of them, so Mönchengladbach contributes both
  Mönchengladbach Hbf and Rheydt Hbf, giving 61 stations. For each station
  we keep only: StaDa station number, EVA number, name, city, population,
  latitude and longitude.
- **Consequences:** `data/processed/top_stations.json` (`top_stations.py`).

## D5. Use JSON files for now, move to SQLite for timetable data
- **Date:** 2026-10-20
- **Status:** Accepted
- **Decision:** Station and city reference data stays in JSON and is joined
  in Python. When we start collecting timetable and delay data, we move to
  SQLite.
- **Why:** The reference data is ~130 rows, so a database adds setup without
  saving work. Timetable data will grow continuously and needs querying by
  station, train and time.

## D6. Verify each station's EVA number against the Timetables API
- **Date:** 2026-10-20
- **Status:** Accepted (follow-up open, see below)
- **Context:** StaDa marks one EVA number per station as `isMain`. For Berlin,
  the Timetables API returns no trains for that number.
- **Decision:** Don't trust StaDa's `isMain` EVA blindly. Check every station's
  EVA numbers against the Timetables `/plan` endpoint.
- **Findings** (checked 2026-10-20, 18:00 hour, all 72 EVA numbers of the 61 stations):
  - Berlin's main EVA (`8011160`) has no trains. Main-line trains are on
    `8098160` ("Berlin Hbf"), S-Bahn on `8089021`. The Timetables
    `/station` lookup also returns `8098160` for Berlin Hbf.
  - Hamburg, München, Frankfurt, Leipzig, Stuttgart and Potsdam have trains on
    their main EVA, plus extra EVA numbers for S-Bahn or underground
    (*tief*) platforms. München also splits two regional platform groups
    (Gl. 27–36, Gl. 5–10) onto separate EVA numbers.
  - Leipzig's `8089318` is not a valid Timetables EVA (HTTP 400).
  - Every other station works with its main EVA.
- **Follow-up:** Resolved by D8 (no S-Bahn). `top_stations.py` still needs
  updating to store the EVA number(s) that actually have trains.

## D7. How to build train journeys from station data
- **Date:** 2026-10-20
- **Status:** Accepted
- **Context:** The Timetables API is per station. To know where a train
  started and how its delay develops along the route, we need to link a
  train's stops across stations.
- **Finding:** Each stop's `id` has the form
  `<trip id>-<YYMMDDHHmm of first departure>-<stop index>`. The first two
  parts are the same at every station on the trip. Verified with ICE 372 on
  2026-10-20: Erfurt (stop 16) → Halle (17) → Berlin (18).
- **To decide:** table design, what to store per stop, how often to poll,
  and how to handle stops at stations we don't collect.
- **Proposal:** six SQLite tables (`stations`, `station_evas`, `stops`,
  `stop_changes`, `stop_messages`, and `journeys` derived later), drawn with
  real example rows at https://claude.ai/artifact/2dpuXf5Ft8pbywym3A2CCw.
- **Decision:** Accept the proposal, including its four suggestions:
  one platform column (split later only if arrival and departure differ);
  collect `stop_messages` from the start; store times with their UTC offset
  (e.g. `2026-10-20T17:18+02:00`); coupled trains are two journeys linked to
  each other.

## D8. Don't collect S-Bahn for now
- **Date:** 2026-10-20
- **Status:** Accepted
- **Context:** S-Bahn trains have their own EVA numbers at some stations
  (see D6), and a few also appear on main EVAs.
- **Decision:** Collect main-line trains only. Skip S-Bahn EVA numbers, and
  skip trains with category `S` even on EVAs we do collect.
- **Why:** With one station per city, we'd see almost none of an S-Bahn
  line's stops (in Berlin, only Hauptbahnhof). S-Bahn delays are interesting
  but need many more stations per city; we may add them later.
- **Consequences:** We collect 63 EVA numbers: the main-line EVA of each of
  the 61 stations (Berlin: `8098160`), plus München's two regional platform
  groups (`8098261` Gl.27–36, `8098262` Gl.5–10), which carry RE/RB trains.
- **Rule used in code** (`station_evas.py`): an EVA is skipped if it has no
  trains or at least 90% of its trains are S-Bahn. A simple majority rule
  was tried first and was wrong: Bonn, Dresden, Essen, Heidelberg,
  Ludwigshafen and Rostock list S-Bahn and main-line trains under the same
  EVA, so it dropped those stations entirely.

## D9. Keep the full history of updates to each stop
- **Date:** 2026-10-20
- **Status:** Superseded by D26 (2026-12-09)
- **Decision:** Store every change we observe for a stop (forecast times,
  platform, cancellation) with the time we saw it, not just the latest value.
- **Why:** The model has to predict from what is known at a given moment,
  such as 30 minutes before departure. Training only on final values would
  leak the answer.

## D10. Collector hosting
- **Date:** 2026-10-20
- **Status:** Accepted
- **Constraints:** The collector must run 24/7, because delays are only
  visible live. The Timetables API allows 60 requests per minute. 63 EVA
  numbers fit at roughly 44 requests a minute (`/rchg` every 90 s per EVA,
  `/plan` and `/fchg` hourly); `/rchg` has not been tested yet.
- **Options considered:** Google Cloud e2-micro, Oracle Cloud Always Free,
  Cloudflare Workers + D1 (100k rows written/day cap), GitHub Actions
  (5-minute minimum, no storage).
- **Decision:** Run the collector on our existing Hetzner VPS.

## D11. SQLite on the VPS's existing disk
- **Date:** 2026-10-20
- **Status:** Accepted
- **Context:** No Postgres is running on the VPS. The VPS has a 40 GB disk.
- **Decision:** Use SQLite (WAL mode) on the VPS's existing disk, with no
  separate volume. The database path is configurable, so it can move to a
  volume later by copying the file. Back up nightly to somewhere off the VPS.
- **Why:** The collector is the only writer and runs on the same machine as
  the database, which is the case SQLite handles best. Nothing to install or
  run. Rough estimate is ~10 GB/year including indexes; to be checked against
  real growth after the first day of collecting.
- **Consequences:** Keep all SQL in one module so a later move to Postgres
  stays contained.

## D12. Add Leverkusen Mitte as a main station
- **Date:** 2026-10-20
- **Status:** Accepted
- **Context:** The code review found that Leverkusen (168k people) was missing
  from the top 60: its main station is "Leverkusen Mitte", so D2's
  `Hbf`/`Hauptbahnhof` name filter skips it. Checked against Wikidata's list
  of cities over 100k, it was the only city above the cutoff we missed.
- **Decision:** Add "Leverkusen Mitte" to the main stations by name
  (`EXTRA_MAIN_STATIONS` in `clean_stations.py`).
- **Consequences:** Leverkusen ranks #49. Heilbronn (#60 before) drops out;
  its EVA stays in the database with `collect = 0`. Still 61 stations and 63
  EVA numbers to collect.

## D13. How Timetables data is parsed and stored
- **Date:** 2026-10-20
- **Status:** Accepted
- **Context:** Building step 2 (XML → rows), checked against live responses
  for Frankfurt(Main)Hbf on 2026-10-20.
- **Findings:**
  - Each `/rchg` entry is the stop's full current change state, identical
    to its `/fchg` entry (25 of 25 matched). Both feeds are parsed and
    stored the same way. Calls 30 s apart overlapped on 24 of 25 stops, so
    polling every ~90 s inside the 2-minute window is safe.
  - `/fchg` reaches back roughly 8–12 hours and a few hours ahead.
  - Message types: `d` delay reason (numeric code), `q` quality, `f` free
    text, `h` disruption notice with a category such as `BAUARBEITEN` and
    no code.
  - `cs="c"` means cancelled; `cs="p"` means reinstated after a cancellation.
- **Decisions:**
  - **Clock change:** times are resolved to Europe/Berlin with the right UTC
    offset. A local time that happens twice (02:00–02:59 when clocks go
    back) is resolved to whichever occurrence is closer to a reference: the
    planned time for forecasts, otherwise the fetch time.
  - **Changes for unknown stops:** if the change-feed entry names the train
    (`tl`), the stop is created from it (e.g. trains added at short notice).
    Otherwise it's skipped; `/fchg` reports it again once its `/plan` hour
    has been fetched. Nothing is buffered.
  - **Schema addition:** `stop_messages` gets a `category` column, so
    disruption categories such as construction work are kept as a possible
    model feature.
- **Consequences:** The collector (step 3) should fetch `/plan` at least 4
  hours ahead, and at startup also the past hours of today, so that
  `/fchg` changes have a stop to attach to. There is no migration tool yet;
  schema changes before deployment mean recreating the local database.

## D14. Store times in UTC; rules for the repeated hour
- **Date:** 2026-10-20
- **Status:** Accepted. Supersedes the time format in D7
  (`2026-10-20T17:18+02:00`) and the clock-change rule in D13.
- **Context:** The code review of step 2 found that ISO text with mixed
  offsets (`+02:00` in summer, `+01:00` in winter) sorts in the wrong order
  across the clock change, which breaks `ORDER BY` and range queries.
- **Decision:** Store every time as ISO 8601 text in UTC
  (e.g. `2026-10-20T15:18:00+00:00`). Convert to Europe/Berlin when reading.
  When a local time happens twice (02:00–02:59 when clocks go back):
  - a forecast is never read as more than 10 minutes early; among the
    remaining options, the one closest to the planned time wins (the
    smaller delay);
  - a planned departure is never before the stop's planned arrival;
  - the trip start always takes the first occurrence, so every station
    gets the same (trip ID, trip start) and journeys aren't split;
  - a time that doesn't exist (02:00–02:59 when clocks go forward) is
    moved forward an hour.
- **Known limitation:** a planned time in the repeated hour with nothing
  earlier at that stop to anchor it is resolved against the fetch time. A
  trip that really started in the second 02:00 hour gets a start an hour
  early. Both affect a handful of night trains once a year.

## D15. Collector schedule and behaviour
- **Date:** 2026-10-20
- **Status:** Accepted
- **Decision:** One loop (`collector.py`) with three task types, run in this
  priority order when several are due:
  1. `/rchg` for each EVA every 90 s, spread evenly across the interval;
  2. `/plan` for each hour from 12 hours back to 4 hours ahead, fetched
     once per (EVA, hour), new hours added as they come into view;
  3. `/fchg` for each EVA every hour, as a catch-up.
  A rate limiter on the HTTP client spaces every request, retries
  included, at least 1.05 s apart. A failed task is logged and the loop
  continues. If a whole polling interval is missed (e.g. the machine was
  suspended), the task runs once straight away and resumes its rhythm from
  there. SIGTERM/SIGINT stop the loop within about a second.
- **Revised after the code review (same day, before the first commit):**
  - Requests retry once, after 1 s, waiting at most 5 s even if the API
    asks for longer, with a 10 s timeout. `/rchg` has only ~30 s of slack,
    so one slow station must not stall everyone else's polls.
  - A failed `/plan` is retried every 5 minutes for as long as its hour is
    within the 12-hours-back window, instead of giving up after 3 tries
    and losing the hour.
  - The plan window always covers 12 hours back, not only at startup, so
    hours missed during a long pause are fetched.
  - Plan hours are keyed by German local hour, so the repeated 02:00 hour
    on the clock-change night is fetched once (the API can't tell the two
    apart either).
  - The collector refuses to start if `/rchg` would need more than 80% of
    the request budget (86+ EVAs), since `/plan` and `/fchg` would starve.
  - Shutdown polls a stop flag once a second instead of waiting on it,
    which avoids a possible deadlock in the signal handler.
- **Why:** `/rchg` must never fall behind or changes are lost; the plan
  backfill and `/fchg` can wait. Restarting needs no extra recovery logic:
  the startup backfill and the first `/fchg` fill the gap.
- **Measured** (live run, 63 EVAs, 5.5 minutes, 2026-10-20 20:21):
  316 requests at 57.3/min, busiest 60-second window 58, all HTTP 200;
  response time median 0.04 s, max 0.15 s; 231 `/rchg` polls at most 1 s
  late. The startup backfill runs at ~15 plan fetches a minute alongside
  `/rchg`, so it takes ~70 minutes, and the first `/fchg` waits for it.

## D16. Run the collector in Docker Compose on the VPS
- **Date:** 2026-10-20
- **Status:** Accepted. Replaces the systemd service planned in todo.md's
  step 4 (that plan was never a numbered decision).
- **Context:** The VPS (Ubuntu 24.04, ARM64, 4 GB) already runs other
  services (`mybot`, `openclaw-gateway`). It had no Docker and no uv.
- **Decision:** One `collector` service in `compose.yaml`, built from the
  repo's `Dockerfile` (`python:3.13-slim` + uv, locked dependencies) on the
  VPS itself, so it's native ARM64. `restart: unless-stopped`; credentials
  through `env_file: .env`; logs rotated at 5 × 10 MB. Code lives in the
  image; reference data and the database live in `/var/lib/db-ml`, mounted
  at `/app/data`, so the relative `data/...` paths keep working. The
  container runs as UID/GID 10001, which owns the data folder.
- **Why:** Keeps the collector's Python and dependencies separate from
  what's already on the VPS, and makes a redeploy one command
  (`docker compose up -d --build`). The image has the time zone data that
  the clock-change rules (D14) rely on (checked).
- **Consequences:** Runbook in [deployment.md](deployment.md). The
  reference-data pipeline runs in the same image
  (`docker compose run --rm collector ...`).

## D17. Schema migrations with `PRAGMA user_version`
- **Date:** 2026-10-20
- **Status:** Accepted
- **Context:** Once real data is collected, the database can't be recreated
  for a schema change, as it was during steps 1–3 (D13).
- **Decision:** `db.MIGRATIONS` is an ordered list of SQL scripts; the
  database's `user_version` says how many have run. `init_db` applies the
  pending ones at startup, each in one transaction with its version bump,
  and refuses to open a database newer than the code. The schema as of the
  first deployment is version 1. Migrations are only ever appended, never
  edited.
- **Consequences:** The VPS database started on version 1. A database from
  before migrations (version 0) becomes version 1 without changes, since
  version 1 only uses `CREATE ... IF NOT EXISTS`.

## D18. Remember fetched `/plan` hours in the database
- **Date:** 2026-10-20
- **Status:** Accepted. Changes D15's restart behaviour.
- **Context:** The collector kept the list of fetched plan hours in memory
  only, so every restart fetched all 17 hours × 63 EVAs (~1,070 requests,
  ~70 minutes) again, and the `/fchg` catch-up waited behind them. We expect
  many restarts while building the project; restarting more often than
  every 70 minutes would have kept `/fchg` from ever running.
- **Decision:** New table `plan_fetches (eva, hour_label, fetched_at)`,
  added by migration 2 (D17). A plan hour is recorded once its stops are
  saved, or when the API rejects it (400/404, which a retry won't change).
  Failed fetches aren't recorded, so they're retried as before. At startup
  the collector skips hours already recorded.
- **Consequences:** A short restart fetches only the hours it missed, and
  `/fchg` catches up within a minute or two. A restart now costs the few
  seconds of downtime, which `/rchg`'s 2-minute window covers. The table
  grows by ~550k small rows a year. The first start after this change still
  fetches everything once, since earlier fetches weren't recorded.

## D19. Model training in its own package and container on the VPS
- **Date:** 2026-10-20
- **Status:** Superseded by D28 (2026-12-09)
- **Context:** The model will be trained on the VPS; the frontend will be
  hosted elsewhere. The VPS has 2 vCPUs and 4 GB of RAM, ~1.8 GB of which
  other services already use, and the collector must never be starved.
- **Decision:** Train on the VPS, set up like this:
  - Training code in its own uv workspace member (e.g. `model/` with its
    own `pyproject.toml`), importing `db_ml` for shared database code. The
    heavy ML dependencies stay out of the collector image.
  - Its own image and a `trainer` service in `compose.yaml` with a compose
    profile, so `docker compose up -d` doesn't start it; run on demand with
    `docker compose run --rm trainer`. CPU and memory limits (e.g. 1 CPU,
    1.5 GB) so training can't take the collector or the other services down.
  - Train from the nightly backup copy, not the live database: a long read
    transaction on the live database stops WAL checkpoints, so the WAL file
    grows while training runs.
- **Consequences:** Where the prediction API runs is still open (D20).

## D20. Where the prediction API runs
- **Date:** 2026-10-20, decided 2026-10-21
- **Status:** Accepted
- **Context:** The frontend will be hosted elsewhere, not on the VPS (D19).
  The prediction API needs the trained model and recent delays from the
  collector's database.
- **Earlier leaning:** on the VPS, as its own compose service behind HTTPS.
- **Decision:** For now the API runs locally, in a Docker container on the
  laptop. We decide where it runs in the cloud once there's enough data
  and the model has been tuned (D22).
- **Consequences:**
  - The model is trained on the VPS (D19) and copied to the laptop.
  - Its features need recent delays (7- and 28-day windows, D22), so the
    API reads a database copy brought over from the VPS, e.g. the
    nightly backup copy (D24). Predictions are only as fresh as that copy.
  - If the API fetches tomorrow's `/plan` itself, it shares the DB API
    rate limit with the collector, which already uses ~57 of its 60
    requests a minute. That needs a plan before the API makes live calls.

## D22. What the model predicts, and from which features
- **Date:** 2026-10-21
- **Status:** Open (target decided, extended by D25; features are hypotheses until EDA)
- **Decided:** The model answers "how late will the train I'm taking
  tomorrow be?", a day or more ahead. Predicting a train already running
  (live delay) is out of scope: no value in it for us.
- **Decided: delay bands, not one number.** The target is the arrival at
  the station where you get off, as one of: on time (under 6 min, DB's
  definition), 6–15, 15–30, 30–60, 60+ minutes, or cancelled. A
  classifier gives a probability per band, from which P(late) and an
  expected delay follow.
- **Why bands:** a day ahead, most of what makes a train late (a fault, a
  signal failure, someone on the tracks) hasn't happened yet, so even
  with perfect features the outcome stays spread out: usually on time,
  sometimes very late. A single number, the conditional mean, describes
  that badly and is pulled around by rare long delays. Bands also give
  cancellation a place. To be checked in EDA: if a plain regression's
  errors turn out narrow, revisit.
- **Consequence:** Every feature must be known a day ahead. In training,
  features for a stop are computed only from data before a cutoff (e.g.
  24 h before its planned time), so the model never sees what it couldn't
  know then.
- **Features:** the hypotheses, and whether we collect what each needs,
  are kept in [features.md](features.md). We test them with EDA once
  there's enough data (about four weeks).
- **Calibration plan (2026-10-21):** the band probabilities are what users
  read, so they must be calibrated:
  - Freeze the classifier and fit `p = softmax(z / T + b)` on its raw
    per-band scores `z` (LightGBM: `predict(..., raw_score=True)`): one
    temperature `T` plus one bias per band, 7 parameters, by minimising
    log loss. Plain temperature scaling only fixes overall over- or
    under-confidence; the biases also correct drifting base rates (a
    stormy week, construction season, a strike).
  - Split by time, never at random, since the same train on neighbouring
    days would land on both sides: e.g. weeks 1–6 train the model, week 7
    fits `T` and `b`, week 8 is the untouched test. The calibration week
    comes after the training weeks.
  - Refit `T` and `b` on the latest week regularly (seconds, no
    retraining) to follow drift, e.g. weekly after the nightly backup.
  - Check with reliability diagrams per band and for the combined numbers
    users see (P(6+ min late) is a sum of bands), plus log loss and Brier
    score before and after.
  - The rare bands (60+, cancelled) have few examples per week: fit on two
    or three weeks pooled, or keep their biases close to zero.
- **Note:** D21 is the station2vec experiment, on its own branch.

## D23. Store the attributes the feature list needs (migration 3)
- **Date:** 2026-10-21
- **Status:** Accepted
- **Context:** Checking the feature hypotheses (D22,
  [features.md](features.md)) against the real XML showed four attributes
  DB sends that we didn't store. DB doesn't keep them, so every day
  without them is lost.
- **Decision:** Migration 3 adds:
  - `stops.operator` (`tl o`), e.g. `80` for DB Fernverkehr (F2).
  - When a cancellation was announced (`clt`), as `arrival_cancelled_at`
    and `departure_cancelled_at` on `stops` and `stop_changes` (F24). This
    tells cancellations known a day ahead from same-day ones.
  - A diverted train's changed path (`cpth`), as `changed_route_before`
    and `changed_route_after` on `stops` and `stop_changes` (F25). Empty
    text means DB sent it empty, which it does for cancelled events.
  - When a disruption notice applies (`from`, `to`) and its priority
    (`pr`), as `valid_from`, `valid_to` and `priority` on `stop_messages`
    (F23). Construction notices carry these, e.g. 14–25 Oct 2026.
- **Consequences:** Rows from before the migration have NULL in the new
  columns. Cancellation time and changed path are part of the snapshot, so
  after the deploy, stops that have them get one extra `stop_changes` row
  the next time they're seen. Messages are still stored once per stop
  (`INSERT OR IGNORE`), so a notice whose validity DB later extends keeps
  its first dates on that stop; new stops get the new dates.

## D24. Nightly backup to a Hetzner Storage Box with Borg
- **Date:** 2026-10-21
- **Status:** Accepted (running on the VPS since 2026-10-21)
- **Context:** The database exists only on the VPS disk. A consistent copy
  of a SQLite database in WAL mode can't be taken by copying the file while
  the collector writes. Training should read a copy, not the live file
  (D19).
- **Decision:**
  - Every night at 03:30 (VPS local time), a root systemd timer runs
    `deploy/backup/db-ml-backup.sh`: SQLite's online backup (`.backup`,
    which is consistent while the collector writes) into
    `/var/lib/db-ml-backup/db_ml.sqlite`, then `PRAGMA integrity_check`.
    Only a copy that passes replaces the previous one. That copy is the
    file training reads (D19).
  - The copy goes into a BorgBackup repository on the Storage Box, over
    SSH on port 23, with zstd compression. Borg deduplicates, so a full
    copy every night only uploads what changed; that's why it's `.backup`,
    which keeps SQLite's page layout, and not `VACUUM INTO`, which
    rewrites every page.
  - Kept: 14 daily, 8 weekly and 12 monthly archives.
  - Not encrypted: the data is public timetable data, and a lost
    passphrase would make every backup useless.
  - SQLite runs as the collector's user (10001), so it never leaves
    root-owned files next to the live database.
  - `db-ml-backup-check` is the restore test: it extracts the newest
    archive to a temporary folder, checks its integrity and prints row
    counts.
- **Why Borg over plain rsync of dated files:** keeping weeks of history
  costs little more than one copy, and it does compression, retention and
  checks itself. Hetzner supports it on Storage Boxes.
- **Consequences:** Setting it up needs root on the VPS and the Storage
  Box password once (`deploy/backup/install.sh`), so the user runs it.
  The Storage Box needs SSH support and external reachability turned on,
  even though the VPS is at Hetzner too (found during setup).
  Failures show in `systemctl --failed` and the journal; nothing alerts
  yet.

## D25. Predict the departure delay at the boarding station too
- **Date:** 2026-12-09
- **Status:** Accepted
- **Context:** The question users ask is "I'm taking the 9:00 from Berlin
  to Hamburg tomorrow: what's the chance it leaves late, and that it
  arrives late?" D22 only named the arrival.
- **Decision:** Two predictions per journey, both in D22's bands (on time
  means under 6 minutes late, so early counts as on time; cancelled is a
  band): the departure at the station you board, and the arrival at the
  station you get off. Each is a value of one stop, so the model trains on
  one row per stop, not per pair of stations. A user's journey is looked
  up as the train's stop at the boarding station plus the same trip's stop
  at the alighting station (same `trip_id` and `trip_start`, later
  `stop_index`).
- **Findings (2026-12-09):**
  - Berlin Hbf → Hamburg Hbf on 3 Dec 2026: 33 trains (21 ICE, 6 FLX,
    4 RJ, 2 D), every one with a departure forecast at Berlin and an
    arrival forecast at Hamburg; one cancellation, recorded at both.
  - Network-wide, 1–7 Dec, buses excluded: of 191,296 pairs of a departure
    and a later collected station named in its route, all 191,296 link to
    the trip's stop at that station.
- **Consequences:** Both stations must be among the 61 we collect (D4):
  smaller stations along the way can be neither. The departure forecasts
  carry the same caveats about forecast quality as arrivals (D26).

## D26. Keep each stop's latest state, not its full history (migration 4)
- **Date:** 2026-12-09
- **Status:** Accepted
- **Supersedes:** D9.
- **Context:** D9 kept every update to a stop so a model could predict
  from what was known e.g. 30 minutes before departure. D22 then moved
  the prediction to a day ahead and ruled out live prediction, so no
  live update of a trip can be a feature any more. The history ran at
  about 10 rows per stop (11.0M `stop_changes` rows for 1.14M stops by
  4 Dec) and is likely most of the ~87 MB/day the database grows (not
  measured per table).
- **Findings (2026-12-09, 119,213 arrivals 1–8 Dec, cancellations left
  out):**
  - The Timetables API has no actual times, only the planned time (`pt`)
    and DB's current forecast (`ct`). The last forecast stands in for the
    actual time. 98% of arrivals had a forecast.
  - DB keeps updating the forecast until the train arrives: for about
    three quarters, the last update came within 2 minutes of the arrival
    or later. Near arrival it jitters by 1–3 minutes (e.g. NWB 75088 into
    Bremen Hbf on 5 Dec: 13–14 minutes late for 40 minutes, final 13).
  - About 10% were last updated more than 15 minutes before arriving. Of
    the 7,630 last updated over an hour before, 7,544 had a forecast equal
    to the planned time: set early and never moved, not missed changes.
    They cluster in buses (45% of bus arrivals) and some private operators
    (NBE 32%, CB 29%, MRB 23%, SBH 20%, OE 18%) against 1.6% for ICE, so
    DB probably has no live data for them and shows "on time" by default.
  - `/rchg` covers the last 2 minutes and is polled every 90 s, so it sees
    every change as long as no poll is missed.
- **Decision:**
  - `save_changes` updates a stop's `changed_*` columns and
    `last_updated_at` when its state differs, and writes no
    `stop_changes` rows. Messages are stored as before.
  - Migration 4 adds `rchg_polls` (the last successful `/rchg` per EVA)
    and `rchg_gaps` (`eva`, `gap_start`, `gap_end`): a gap is recorded
    whenever two successful polls of a station are more than 2 minutes
    apart, including across collector restarts. Gaps are logged as
    warnings and counted in the 5-minute summary.
  - Polling stays as it is. Polling `/fchg` instead of `/rchg` every 90 s
    (same number of requests) would give an exact "last seen" for every
    stop, but `/rchg` already sees every change, and `/fchg` would return
    the same stale value where DB has no live data.
  - The existing `stop_changes` rows stay until EDA has used them (e.g. to
    check that final values are stable), then the table is dropped and
    the space reclaimed.
- **Consequences:**
  - Training should leave out stops whose arrival or departure falls in
    a gap at their station. `/fchg` (hourly, and at startup) catches up
    stops still to come, so what a gap loses is mostly stops that left
    during it.
  - `rchg_polls` starts empty, so the restart that deploys migration 4
    isn't recorded as a gap.
  - EDA checks, per operator, how often forecasts never moved; buses
    (mostly rail replacement) and operators whose "on time" can't be
    trusted get left out or flagged.
  - D23's note about extra `stop_changes` rows no longer applies.

## D27. What the first EDA settles for the model
- **Date:** 2026-12-09
- **Status:** Accepted (operators: Open until the model's calibration is
  checked)
- **Context:** The first EDA ([eda.md](eda.md)) on 21 Oct – 8 Dec 2026:
  822,602 arrivals and 822,506 departures.
- **Decided:**
  - **Bands stay (D22's open check).** Grouped by a train's own 28-day
    average delay, outcomes still spread widely (worst tenth: median
    15 min, 90th percentile 57 min, 10th percentile 1 min), so a single
    number describes them badly.
  - **Label:** the last forecast, as D26 assumes. At the moment of
    arrival, DB's forecast was within 2 minutes of it for 97.2% of
    arrivals. Early counts as on time (only 0.8–3.6% are over a minute
    early).
  - **Left out of training:** buses; stops with neither a forecast nor a
    cancellation (0.2%); stops cancelled before their service day (16% of
    cancellations; the app shows these as cancelled instead of
    predicting); stops in an `rchg_gaps` gap at their station (D26); stops
    planned 23:00 UTC 24 Oct – 03:00 UTC 25 Oct 2026 (clock change, 58
    stops with hour-sized errors).
  - **First features:** the train's and the route's past 7 and 28 days
    (F3, F4), operator and category (F1, F2), position in the trip (F5,
    F6), planned stop time (F10), the station and its past (F11), route
    cancellations (F21), and the cheap time features (F14, F15). Dropped
    for now: network-wide lateness (F19; scores below zero with seven
    weeks), construction notices as stored (F23; no signal), and
    diversions (F25; only the final route is stored, so it leaks).
- **Open:** whether some operators' "on time" can be trusted. Their
  forecasts sit at exactly 0 minutes far more often (CB 63%, MRB 57%,
  against 13% for ICE), but all show some live deviations. Kept for now;
  decide from the model's calibration per operator.

## D28. Train the model on the laptop, from extracts of the backup
- **Date:** 2026-12-09
- **Status:** Accepted
- **Supersedes:** D19.
- **Context:** D19 put training on the VPS, capped at about 1 CPU and
  1.5 GB so the collector is never starved. D20 then put the prediction
  API on the laptop, reading a copy of the data from the VPS. The first
  EDA (D27) pulled compact extracts of the nightly backup copy to the
  laptop and built 1.6M labelled rows in DuckDB in minutes. The laptop
  (Apple M1, 8 cores, 8 GB) has far more room than D19's caps allow, for
  trying several models and settings.
- **Decision:**
  - **Train on the laptop.** The VPS only collects and backs up.
  - **Data:** a standard-library-only extract script runs in the
    collector image on the VPS, against the nightly backup copy (never
    the live database, for D19's reason: a long read stops WAL
    checkpoints), and streams gzip CSV over SSH. Only the columns
    training needs; route strings are reduced to stop counts and end
    points. No full database copy: the database is several GB and the
    laptop's disk is short.
  - **Code in `model/`, its own uv project** (own `pyproject.toml` and
    `uv.lock`), not a workspace member. The collector's image and lock
    file stay as they are and the ML libraries never reach the VPS.
    `db-ml` is only a dev dependency, so tests can build the real schema.
    No `trainer` compose service.
  - **Feature cutoff:** whole days. For a stop on German local day D, the
    past-window features use days up to D−2, which always ends at least
    24 hours before the stop (D22's cutoff). The EDA used days up to D−1,
    which is slightly optimistic for morning trains.
  - **Labels and exclusions as in D27.** Past windows are built from the
    same rows, plus stops cancelled before their service day (they are
    part of a train's record).
- **Consequences:**
  - Retraining is a manual job on the laptop: pull the extracts, build
    the features, train.
  - The local prediction API (D20) can load the model file directly.
  - If the laptop's disk gets tight, extracts can be limited to a date
    range.

## D29. How models are scored and compared
- **Date:** 2026-12-09
- **Status:** Accepted
- **Context:** The first model needs a bar to clear, and every later model
  should be compared with it on equal terms. In the EDA, log-loss scores
  alone were hard to read; AUC was easier.
- **Decision:**
  - **Split by time** (D22): the last 14 complete days are the test days,
    the 7 before them the validation days, everything earlier the
    training days. A day is complete when it has at least half the median
    number of stops per day, which drops the first collected day and the
    day of the backup. Tuning (and D22's calibration) uses only the
    validation days; the test days are only scored.
  - **Scores, on the test days, for arrivals and departures separately:**
    AUC for late or not (6+ minutes or cancelled) as the headline; log
    loss in bits and the share of uncertainty removed against predicting
    the overall band shares; Brier score for late or not; calibration of
    P(late) in ten equal groups; mean predicted against observed share per
    band.
  - **Baseline:** the train's own band shares at this station over the
    past 28 days, pulled towards the overall shares with a strength tuned
    on the validation days (`db_model.baseline`). A model is only worth
    keeping if it beats it.
  - Results are kept in [model.md](model.md), newest at the bottom.
- **First result (2026-12-09):** the baseline scores AUC 0.744 for
  arrivals and 0.788 for departures, removing 9.0% and 11.9% of the
  uncertainty, but it hedges: its safest tenth of arrivals was predicted
  18% late and was 10%.

## D30. The first model is scikit-learn's gradient-boosted trees
- **Date:** 2026-12-09
- **Status:** Accepted
- **Context:** D22's calibration plan used LightGBM as its example.
  LightGBM needs `libomp` from Homebrew on macOS; scikit-learn's
  `HistGradientBoostingClassifier` is the same kind of model (histogram
  gradient boosting), installs with uv alone, handles text columns as
  categories, takes a separate validation set for early stopping, and
  gives raw per-band scores (`decision_function`) for D22's calibration.
- **Decision:** the first model is `HistGradientBoostingClassifier` over
  the six bands (`db_model.trees`), with D22's temperature-and-bias
  calibration fitted on the validation days. Revisit LightGBM only if
  training gets slow or we need something it has and scikit-learn
  doesn't.
- **First result (2026-12-09, [model.md](model.md)):** AUC 0.754 for
  arrivals and 0.800 for departures (baseline 0.744 and 0.788), 11.5% and
  15.2% of uncertainty removed (baseline 9.0% and 11.9%), and much better
  calibrated than the baseline.

## D31. The first app: a local API and a React frontend
- **Date:** 2026-12-09
- **Status:** Accepted
- **Context:** The user wants to enter a start and an end station and a
  day, and see how late each train is likely to be, as a distribution
  over the bands (D22, D25). The collector only fetches `/plan` up to 4
  hours ahead (D15), so the data holds no timetable for tomorrow.
- **Decision:**
  - **Tomorrow's trains come from last week.** For a day that isn't in
    the data, the trains are those of the latest complete day with the
    same weekday, moved to the day asked about at the same local times.
    The app says which day it used, and warns when DB's yearly timetable
    change (the second Sunday of December) falls in between. A day that is
    in the data uses its own trains and also shows what happened.
  - **Days that can be asked about:** from the first day whose 28-day
    windows lie wholly in the data, to two days after the last complete
    day (the D28 cutoff), so tomorrow works when the data runs to
    yesterday.
  - **Same features as training.** `db_model.predict` builds a journey's
    rows with the SQL the training tables use (`features.py`); the past
    windows are aggregates over the same daily counts. Checked on real
    data: for 6,000 stops of 3 Dec the features equal the training rows
    exactly; a test checks the same on made-up stops.
  - **API:** FastAPI in the `model/` package (`db_model.api`,
    `uv run db-model-serve`), on localhost only. It opens the local DuckDB
    read-only and loads the saved models (D28's consequence). Startup
    takes about 5 s, a search about 0.3 s.
  - **Frontend:** React with Vite and TypeScript in `frontend/`, tested
    with Vitest and React Testing Library. Vite's dev server forwards
    `/api` to the API. Each train shows the chance of leaving and of
    arriving on time, and opens to show both distributions as segmented
    bars plus a table. The bands are an ordered blue ramp, light to dark,
    and cancelled is grey; the colours were checked with a palette
    validator for light and dark mode.
  - **Not in Docker yet:** D20 says the API runs in Docker on the laptop.
    For one local user, `uv run` does the same with less to maintain;
    revisit when the API moves off the laptop.
- **Consequences:**
  - A train that ran last week but not tomorrow (or the other way round)
    is shown wrongly. Real plans for tomorrow would need `/plan` (open
    question in [features.md](features.md)) and room in the rate limit
    (D20).
  - Predictions are only as fresh as the last pull of the extracts.
  - The saved models were trained on the days before the validation and
    test weeks (D29). The app should use a model refitted on all complete
    days (to do).

## D32. The app's model is fitted on every complete day
- **Date:** 2026-12-09
- **Status:** Accepted
- **Context:** The models scored in D29/D30 were trained only on the days
  before the validation and test weeks, three weeks short of the latest
  data. The app (D31) should use everything we have.
- **Decision:**
  - A second fit, `db-model-final`, uses the tuned settings on every
    complete day except the last 7; those stop the training early and fit
    D22's calibration, which D22 wants on the latest week. Saved as
    `final_<kind>.joblib`, which the app loads; the scored models stay as
    `trees_<kind>.joblib`.
  - It has no test days, so it isn't scored. The scored fit's results
    stand for it: same settings, more data.
- **First fit (2026-12-09):** trained 21 Oct – 1 Dec, calibrated 2–8 Dec.
  That week was more punctual (40.3% of arrivals late, against about 45%
  in the two weeks before), so the calibration lowers the late bands and
  the app predicts less lateness than before ([model.md](model.md)).
- **Consequences:** Retraining for the app means pulling fresh extracts,
  `db-model-features`, then `db-model-final`. One week of calibration
  follows drift quickly but is noisy; whether to pool two weeks is in the
  to-do list.


## D33. Each card's headline: on time, or the likeliest delay
- **Date:** 2026-12-10
- **Status:** Accepted
- **Context:** The app's cards said how likely the train is to be on time
  ("Likely late"), not how late. Naming the single most likely band
  instead doesn't work: "on time" is the biggest band for about 90% of
  trains, even when lateness is more likely overall. On 10 Dec, Berlin →
  Hamburg had "on time" as the biggest band for 61 of 66 departures and
  arrivals, but under 50% for 42 of them.
- **Decision:**
  - If the chance of being on time is 50% or more: "Probably on time",
    with that chance and the likeliest delay otherwise ("89% chance ·
    otherwise likeliest 6–15 min late").
  - If not: the likeliest of the delay bands and cancelled, compared
    among themselves ("Probably 6–15 min late"), with the chance of being
    late and of that band ("59% chance late · 6–15 min: 30%").
  - The bars, table and face stay as they were.
- **Consequences:** The headline can name a band with only about 30%
  chance; the detail line shows that number, and the bars show the rest.
