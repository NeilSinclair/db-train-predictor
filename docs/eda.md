# Exploratory data analysis

First pass, 2026-12-09, on seven weeks of data. What it found, and what it
settles for the model ([D27](decisions.md)). The feature hypotheses it
tests are in [features.md](features.md).

## Data

- **Source:** the nightly backup copy of 9 Dec 2026, 02:38 UTC (schema
  version 3, before D26), never the live database.
- **Window:** German local dates 21 Oct – 8 Dec 2026 (49 days). 20 Oct
  was a partial first day, and operators are stored only from 21 Oct (D23).
- **Left out:** buses (mostly rail replacement), and the 0.2% of stops with
  no forecast and no cancellation.
- **Size:** 822,602 arrivals and 822,506 departures at our 61 stations.
- **Update history:** 1–7 Dec only (1.48M rows), to check the labels.

## The labels

**The final forecast works as the actual time.** DB's API has no actual
times (D26). Comparing the forecast DB showed at the moment of arrival with
our final value, 1–7 Dec:

| | Within 2 min of final | Same "6+ late or not" |
|---|---|---|
| Forecast shown at the arrival time | 97.2% | 97.7% |
| Forecast shown 15 min before | 72.3% | |

Where the final moved after the arrival time (2.8%), it was usually a few
minutes later (median +3): DB catching up with what happened, not noise.

**Early arrivals are rare:** 3.6% of ICE and 0.8% of RB arrivals are more
than a minute early, and the 1st percentile is −5 min. Counting early as
on time (D22, D25) loses little.

**Some operators' forecasts rarely move.** Share of arrivals exactly on
time (0 min), against 13% for ICE:

| Category, operator | Exactly 0 min | 1–5 min | 6+ late |
|---|---|---|---|
| CB (České dráhy) | 63% | 33% | 3% |
| RE / RB, DB Regio `800165` | 60–61% | 26–28% | 6–9% |
| MRB (`CXRE`) | 57% | 30% | 10% |
| BRB, NBE, OE, ENO | 35–39% | 37–49% | 12–23% |

It's a gradient, not a split: every operator shows 1–5 minute deviations,
so all are at least partly tracked. None is left out for now; per-operator
calibration of the model will show whether their "on time" can be trusted.

**Our late shares look high.** 6+ minutes late or more, among arrivals
that ran: ICE about 55% (median 7 min), IC 57%, RE 39%, RB 27%. Our
stations are big hubs where delays build up, and the shares are steady
week to week, but they're above what DB publishes for its network. To be
checked against DB's monthly punctuality figures for Oct–Nov 2026.

## The target: bands

| Band | Arrivals | Departures |
|---|---|---|
| on time (under 6 min) | 56.6% | 66.3% |
| 6–15 | 21.0% | 15.2% |
| 15–30 | 10.6% | 8.0% |
| 30–60 | 5.2% | 4.1% |
| 60+ | 1.7% | 1.3% |
| cancelled | 5.0% | 4.9% |

Departures are more often on time, since many trains start or turn
around at our hubs.

**Bands, not one number (D22 confirmed).** Even grouped by the train's own
average delay over the past 28 days, outcomes stay spread out. Arrivals,
25 Nov – 8 Dec:

| Train's 28-day mean delay | Actual delay: 10th / 25th / median / 75th / 90th percentile | Late or cancelled |
|---|---|---|
| under 2 min (lowest tenth) | 0 / 0 / 0 / 2 / 5 | 9% |
| 7–8.6 min (middle) | 0 / 1 / 4 / 9 / 18 | 42% |
| over 18.6 min (highest tenth) | 1 / 5 / 15 / 32 / 57 | 75% |

For the worst trains, "15 minutes" would hide that one in ten is over
57 minutes late and one in ten is almost on time. A probability per band
says that; a single number can't.

**Cancellations known a day ahead:** 16% of cancelled arrivals were
cancelled before their service day. Those aren't predictions: the app
should say "cancelled", and training should leave them out.

## Features

### How the features were scored

Each feature was checked on its own, by asking whether knowing it helps
you guess if a train will be late. Take the operator (made-up numbers):

- **Knowing nothing**, all you can say is "about 43% of trains are late,
  so this one has a 43% chance".
- **Knowing the operator**, you use each operator's own record from the
  earlier weeks (21 Oct – 24 Nov):

  | Operator | Share late in the past |
  |---|---|
  | Operator A | 25% |
  | Operator B | 60% |

  An Operator A train gets 25%, and an Operator B train gets 60%.

- **The check:** on the last two weeks (25 Nov – 8 Dec), which weren't
  used for those percentages, see which guesses came closer to what
  happened: the plain 43%, or the per-operator ones. If the operators'
  trains all behave alike, the per-operator guesses are no better and
  the feature is useless. If Operator B really is worse, they're clearly
  better and the feature is useful.

The **score** is how much better the guesses got. The check uses the six
bands rather than just late or not, and numbers (like minutes since the
trip started) are first split into ten equal-sized groups.

Technically, the score is the drop in log loss: the average of minus the
log of the probability given to the band that happened, which is lower
when the guesses are better. 0% means the feature tells us nothing, and
"below 0" means it made the guesses worse.

This isn't a model. It's a quick screen of which columns carry signal at
all. It can't show what a feature adds on top of the others (train and
route largely say the same thing), or how features combine. That's the
model's job, but a feature that scores zero alone rarely helps much.

### Scores

| Feature | Arrivals | Departures |
|---|---|---|
| F3 this train at this station, share late, past 28 days | 8.5% | 12.1% |
| F3 same, mean delay, past 28 days | 8.3% | 11.7% |
| F4 route (first → last station) | 8.5% | 11.2% |
| F4 route, share late, past 28 days | 7.0% | 10.2% |
| F3 / F4 same, past 7 days | 6.6–7.1% | 9.3–10.2% |
| F2 operator | 5.6% | 8.0% |
| F5 planned minutes since the trip started | 4.2% | 8.1% |
| F1 category | 4.2% | 6.2% |
| F10 planned stop time | 0.6% | 5.9% |
| F6 stops before this one | 0.5% | 5.2% |
| First, in-between or last stop | 0.5% | 5.3% |
| Stops after this one | 0.4% | 1.6% |
| Station (which one) | 2.6% | 3.8% |
| F11 station, share late, past 7–28 days | 2.1–2.2% | 3.5% |
| State, and its share late | 1.6–1.8% | 2.6–3.0% |
| F21 route cancellations, past 28 days | 2.0% | 2.9% |
| F24 cancelled before the service day | 1.9% | 2.1% |
| F15 hour, F14 weekday, F12 trains that hour, F7 trip length | 0.4–0.6% | 0.3–0.7% |
| F9 coupled | 0.2% | 0.2% |
| F23 construction notice known a day ahead | 0.0% | 0.0% |
| F19 whole network, share late, past 1–28 days | below 0 | below 0 |

What this says:

- **A train's own track record is the best evidence**, then its route
  (F3, F4). 28 days beats 7 days, so longer memory helps; with more data,
  test longer windows.
- **Where the train is on its journey matters**, especially for
  departures: delay builds up along the route (F5, F6), and a long planned
  stop lets a late train catch up (F10). For departures, F6 mostly marks
  the first station; see below.
- **Operator and category** carry a lot (F1, F2).
- **Time of day and weekday carry little** on their own. Keep them as
  cheap model inputs; they may matter in combination.
- **Network-wide lateness (F19) is worse than nothing** with seven weeks:
  each value covers only a few days, so it learns those days' noise. Drop
  it for now; revisit with a year of data, for seasons.
- **Construction notices (F23) say nothing as stored.** 8.4% of arrivals
  carry one known a day ahead, but they're long-running notices for the
  whole station (409 distinct, median validity 29 days), not about the
  train. A notice on the route, or one starting that day, might still
  matter; not tested.
- **Diversions (F25) can't be a day-ahead feature as stored:** only the
  final route is kept (D26), with no time, so most are same-day changes.
  Planned diversions are already in the planned route.

### Why position matters more for departures

At a station in between, a train's arrival and departure delays move
together: correlation 0.96, and they agree on late or not 93% of the
time. The difference comes from the ends of the route, where only one of
the two exists:

| | Departures on time | Arrivals on time |
|---|---|---|
| First station | 83% (355k) | — |
| Stations in between | 54% | 53% |
| Last station | — | 61% (355k) |

- **Departures:** 43% of them leave from the first station, and most of
  those leave on time because the train hasn't picked up any delay yet.
  "0 stops before" picks out that whole group, so F6 scores 5.2%; a
  first / in-between / last flag scores the same (5.3%). F6 is mostly
  that flag.
- **Arrivals:** the special group is the last station, which is on time
  more often (61% vs 53%), maybe because the timetable has slack before
  the end (not checked). F6 can't see it, as it counts stops already
  made. Stops after this one, or the flag, can see it, but they score
  only 0.4–0.5%: the gap is too small to say much.
- **Minutes since the trip started (F5) beats stop counts for arrivals**
  (4.2% vs 0.5%). How long a train has been running says more than how
  many stops it has made, probably because long runs are mostly
  long-distance trains. F5 overlaps with category (F1) here.

For the model: keep F5 and the first / in-between / last flag; stops
before and stops after add little beyond them.

## Data problems found

- **Clock change, 25 Oct 2026:** 58 stops (of 1.25M) have delays off by
  about an hour. Change entries from `/fchg` and `/rchg` carry no planned
  time, so a forecast in the repeated 02:00 hour is resolved against the
  fetch time, not the planned time as D14 intends. One fetch per station
  per local hour worked as designed. Leave out stops planned 23:00 UTC
  24 Oct – 03:00 UTC 25 Oct; fix the parser before 31 Oct 2027 (to-do).
- **Messages flagged as deleted** (`del`): can't be checked from stored
  data, since the flag isn't stored. Still open in the to-do list.

## How to rerun

```sh
# On the VPS, per table (stations, plan_fetches, messages, stops, history):
ssh neil@46.62.159.140 'docker run --rm -i --user 10001:10001 \
    -v /var/lib/db-ml-backup:/b:ro --entrypoint python db-ml \
    - /b/db_ml.sqlite stops' < experiments/eda/extract.py > data/eda/stops.csv.gz

uv run --group eda python experiments/eda/load.py      # into data/eda/eda.duckdb
uv run --group eda python experiments/eda/features.py  # arrivals, departures
uv run --group eda python experiments/eda/evaluate.py  # feature scores
```

The extract is ~130 MB compressed; the DuckDB file ~260 MB.
