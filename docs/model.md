# Model results

Every model is scored the same way (D29), so results can be compared
across this page. Newest at the bottom. Run the commands from `model/`.

## How models are scored

- **Split by time:** the last 14 complete days are the test days, the 7
  before them are for validation (tuning, and later D22's calibration),
  everything earlier is for training. A day is complete when it has at
  least half the median number of stops, which drops the first collected
  day and the day of the backup.
- **AUC, late or not:** take one stop that was late (6+ minutes or
  cancelled) and one that wasn't; how often did the model give the late
  one the higher chance of being late? 0.5 is a coin flip, 1.0 always
  right.
- **Uncertainty removed:** how much the log loss (in bits) drops compared
  with knowing nothing: giving every stop the same answer, the share of
  all stops in each band on the training days (for arrivals about 57% on
  time, 21% 6-15, 11% 15-30, 5% 30-60, 2% 60+, 4% cancelled). It covers
  all six bands and punishes confident mistakes.
- **Calibration:** stops sorted by predicted P(late) and cut into ten
  equal groups; in each, the predicted and the observed share late should
  match, because users read these numbers as chances.

## 2026-12-09: baseline, the train's own record

`uv run db-model-baseline`. For each stop: the band shares of the same
train at the same station over the past 28 days (ending two days before,
D28), pulled towards the overall shares as if k average runs were added.
k = 12 was best on the validation days for both arrivals and departures.
Data: train 21 Oct – 17 Nov, validation 18–24 Nov, test 25 Nov – 8 Dec
2026; about 240k test stops each.

| Test days | Arrivals | Departures |
|---|---|---|
| AUC, late or not | 0.744 | 0.788 |
| Uncertainty removed | 9.0% | 11.9% |
| Log loss, bits (overall shares → baseline) | 1.769 → 1.609 | 1.543 → 1.359 |
| Brier score, late or not (overall → baseline) | 0.244 → 0.203 | 0.220 → 0.172 |
| Test stops whose train has no past runs | 1.3% | 1.3% |

- The average predicted share per band is within about one point of what
  happened on the test days, for every band.
- **It hedges too much.** Calibration of P(late), arrivals: the tenth it
  thinks safest was predicted 18% late and was 10%; the riskiest tenth
  was predicted 72% and was 80%. Departures likewise (12% vs 6%, 67% vs
  77%). The pull towards the overall shares that helps trains with few
  runs drags well-known trains towards the middle too. D22's calibration
  step, or a model with more inputs, should fix that.
- This is the bar for the first real model: AUC above 0.744 and 0.788,
  more uncertainty removed, and better calibration.

## 2026-12-09: gradient-boosted trees (scikit-learn)

`uv run db-model-trees` (about 2 minutes for both). scikit-learn's
`HistGradientBoostingClassifier` over every column in `FEATURES`
(D30): learning rate 0.1, up to 63 leaves per tree, at least 200 stops
per leaf, early stopping on the validation days (43 rounds for arrivals,
57 for departures). D22's calibration (one temperature, one bias per
band) is fitted on the validation days too. Same split as the baseline.

| Test days | Arrivals | Departures |
|---|---|---|
| AUC, late or not (baseline → trees) | 0.744 → **0.754** | 0.788 → **0.800** |
| Uncertainty removed (baseline → trees) | 9.0% → **11.5%** | 11.9% → **15.2%** |
| Log loss, bits | 1.609 → 1.566 | 1.359 → 1.308 |
| Brier score, late or not | 0.203 → 0.198 | 0.172 → 0.164 |

- **Better than the baseline on every score, but not by much in AUC.**
  With the features we have, most of the information is already in the
  train's own record: an ICE that is often late in the evening rush shows
  that in its last 28 days, so operator, hour and the rest mostly repeat
  it. The trees add about one point of AUC and a quarter more uncertainty
  removed. Features we don't have yet (weather forecasts, holidays,
  F17-F22) might add more.
- **Much better calibrated.** Safest tenth of arrivals: predicted 10%,
  observed 9% (baseline: 18% vs 10%). Riskiest tenth: 80% vs 81%
  (baseline: 72% vs 80%). In between, the trees run about 3 points too
  high: the test days were less late than the validation week (42% vs
  the 44% predicted on average). That is the drift D22's weekly re-fit of
  the calibration is meant to follow.
- **Calibration helps a little:** temperature 1.11 (the raw trees were
  slightly overconfident) and negative biases on every late band.
- **What it relies on** (shuffling one group of features at a time on
  50k test stops; drop in AUC):

  | Group | Arrivals | Departures |
  |---|---|---|
  | Train history | 0.049 | 0.033 |
  | Weekday and hour | 0.024 | 0.019 |
  | Operator and category | 0.021 | 0.021 |
  | Position on the trip | 0.016 | 0.042 |
  | Route history | 0.010 | 0.008 |
  | Station | 0.008 | 0.006 |
  | Trains that hour, coupled, station history | ~0 | ~0 |

  Weekday and hour, which scored almost nothing on their own in the EDA,
  are the second most useful group for arrivals here: they matter in
  combination with the other features. Station history adds nothing the
  rest doesn't already say.
- **Per category, the model is too pessimistic for some regional
  operators** on the test days: SBH predicted 40% late, observed 25%;
  NWB 51% vs 40%; ERB 50% vs 42%; OE 26% vs 19%. These include the
  operators whose forecasts often sit at exactly 0 (D27's open
  question), so their "on time" may be less trustworthy than it looks,
  or their lateness changed between the weeks. Not decided yet.

## 2026-12-09: tuned trees

`uv run db-model-tune` tried 16 random settings per target (tree size,
stops per leaf, regularisation, share of features per split), each
trained on the training days and ranked on the validation days only.
Rankings are saved to `data/model/tuning_<kind>.csv`.

- **The settings barely matter.** For arrivals all 16 landed between
  1.592 and 1.613 bits on the validation days (AUC 0.764-0.767);
  departures between 1.313 and 1.330 (AUC 0.805-0.807). Large leaves (at
  least 3,000 stops) did slightly better: the model gains from being
  cautious.
- **Every setting stopped after 40-60 rounds** at learning rate 0.1,
  whatever the tree shape: what the training weeks teach only carries
  over to the next week up to a point.
- **Chosen:** 63 leaves, at least 3,000 stops per leaf, no extra
  regularisation, all features, learning rate 0.05 (now
  `trees.PARAMS`). The shape was within 0.001 bits of the best for both
  targets; 0.05 beat 0.1 on the validation days (arrivals 1.592 → 1.586,
  departures 1.314 → 1.310), and 0.02 added almost nothing for twice the
  time. Training both takes about 3 minutes.

Test days, scored once with the chosen settings:

| Test days | Arrivals | Departures |
|---|---|---|
| AUC, late or not (baseline → first trees → tuned) | 0.744 → 0.754 → **0.758** | 0.788 → 0.800 → **0.803** |
| Uncertainty removed | 9.0% → 11.5% → **12.1%** | 11.9% → 15.2% → **15.9%** |
| Log loss, bits | 1.609 → 1.566 → 1.556 | 1.359 → 1.308 → 1.297 |
| Brier score, late or not | 0.203 → 0.198 → 0.196 | 0.172 → 0.164 → 0.163 |

- A small, real gain. The raw trees are less overconfident now
  (calibration temperature 1.02-1.03, was 1.10-1.11).
- Calibration looks as before: right at the ends (safest tenth of
  arrivals 10% predicted vs 9% observed, riskiest 81% vs 82%), about 3
  points too high in between, from the validation week being later than
  the test days.
- SBH, NWB, ERB and OE are still predicted too late (arrivals: SBH 40%
  vs 25%, NWB 52% vs 40%); tuning doesn't touch that.
- Feature groups rank as before: train history, then weekday and hour,
  operator and category, position on the trip.
- Better settings won't move these numbers much more. Bigger gains are
  more likely from more data (the 28-day histories only fill up from
  19 Nov), new information (weather forecasts, holidays, F17-F22), and
  the operator question.

## 2026-12-09: the app's model, fitted on all days (D32)

`uv run db-model-final`, saved as `data/model/final_<kind>.joblib`, which
the app loads. Same settings as the tuned trees, trained on 21 Oct –
1 Dec, with early stopping and calibration on the latest week, 2–8 Dec.
It has no test days, so the tuned trees' scores above stand for it.

- 68 rounds for arrivals, 67 for departures; calibration temperature 1.03.
- The calibration biases are negative for every late band (arrivals
  -0.14 for 6-15 down to -0.69 for 60+): the latest week was more
  punctual than the weeks before it. Arrivals late (6+ min or cancelled)
  per week: 45.8% and 44.9% in the weeks from 16 and 23 Nov, 40.3% in the
  week from 30 Nov.
- So the app now predicts less lateness than the scored model did. For
  10 Dec, the mean chance of arriving late falls from 70% to 62% on
  Berlin → Hamburg, 71% to 61% on Frankfurt → Berlin, and 63% to 52% on
  Hannover → Bremen.
- This is D22's plan working as intended (the calibration follows the
  latest week), but one week is noisy: a stormy or unusually calm week
  moves every prediction. Worth checking as more weeks come in whether
  two pooled weeks make steadier biases.

## 2026-12-10: calibration per band

D22 asks for reliability checks per band, not only for late or not. For
each band, the test stops of the scored trees (25 Nov – 8 Dec) are sorted
by that band's probability and cut into ten groups. Error is the
stop-weighted mean gap between predicted and observed over the groups.
`db-model-trees` now prints this table (`metrics.band_calibration`).

| Arrivals | Predicted | Observed | Error, raw → calibrated | Top tenth, predicted vs observed |
|---|---|---|---|---|
| on time | 55.6% | 57.9% | 5.1 → 2.6 points | 90.3% vs 90.9% |
| 6-15 | 22.2% | 21.2% | 2.2 → 1.0 | 40.4% vs 37.6% |
| 15-30 | 11.2% | 10.3% | 1.2 → 0.9 | 25.7% vs 25.1% |
| 30-60 | 5.3% | 5.0% | 0.8 → 0.3 | 19.8% vs 19.2% |
| 60+ | 1.9% | 1.7% | 0.3 → 0.3 | 11.6% vs 9.7% |
| cancelled | 3.8% | 4.0% | 0.8 → 0.6 | 13.7% vs 11.5% |

Departures look the same, with smaller errors (on time 2.9 → 1.5 points,
every late band 0.7 or less after calibration).

- **Every band is well calibrated.** Each band's curve follows the
  diagonal from the safest tenth to the riskiest, and after calibration
  no late band is off by more than a point on average. The combined
  numbers users read agree too: P(15+ min or cancelled) in the riskiest
  tenth of arrivals is 58.6% predicted vs 58.9% observed.
- **The calibration halves the error,** mostly in "on time" and 6-15.
  The gap that's left is the shift already known: the test days were
  more punctual than the validation week, so every late band runs a
  little high together. A temperature can't fix that, and neither can a
  better calibration method. Only following the drift can (the biases,
  the open question on pooling weeks).
- **Cancelled is the one band with the wrong spread.** It is too low for
  the safest trains (arrivals: 0.6% predicted vs 0.9% observed in the
  bottom tenth) and too high for the riskiest (13.7% vs 11.5%; departures
  14.1% vs 11.6%). The model is too sure which trains get cancelled.
  Cancellations come in bursts (a closed line cancels many trains at
  once), so a train's past cancellations predict its future ones less
  well than its past delays do. 60+ shows a little of the same at the
  top (11.6% vs 9.7%).
- **No change for now.** The gaps are about 2 points, in the rarest
  bands. A temperature per band (vector scaling, 12 parameters instead
  of 7) would fix the spread of cancelled. Worth trying if it still
  shows once there's more data.

## 2026-12-10: predicting minutes (regression) against the bands

`uv run db-model-regression`. Two regression trees predict the delay in
minutes directly, with the same features, settings and split as the band
trees: one with squared error (learns the average delay, scored by RMSE)
and one with absolute error (learns the median, scored by MAE). They are
compared with simple statistics, and with numbers read off the band
trees' probabilities: the average (each band's chance times that band's
average delay) and the median (where the chances, added up in order,
pass one half, placed inside the band by the spread of its past delays).
Test days 25 Nov – 8 Dec, cancelled stops left out, delays clipped to
0–180 min.

| Arrivals, test | MAE, min | RMSE, min | R² | Within 5 min |
|---|---|---|---|---|
| Overall median (4 min) for everyone | 7.79 | 16.25 | −0.10 | 74% |
| Overall average (9 min) for everyone | 9.24 | 15.51 | 0 | 27% |
| The train's own 28-day average | 7.77 | 14.10 | 0.17 | 55% |
| Bands → average | 7.76 | **13.72** | **0.22** | 54% |
| Bands → median | **6.80** | 14.26 | 0.15 | 69% |
| Regression, squared error | 8.26 | 13.87 | 0.20 | 47% |
| Regression, absolute error | 6.82 | 14.14 | 0.17 | 65% |

Departures rank the same way (bands → average RMSE 12.21 vs regression
12.40; bands → median MAE 5.50 vs regression 5.47).

- **The regressions are no better than the bands.** Read the right way,
  the band probabilities give an average as good as the squared-error
  regression (slightly better: its calibration follows the latest week)
  and a median as good as the absolute-error regression. A separate
  minutes model would add nothing; the bands already hold the
  information, and the whole distribution as well.
- **Minutes are hard to predict a day ahead.** The best R² is about 0.2
  (arrivals) to 0.26 (departures): four fifths of the variation is
  unexplained. The best MAE, 6.8 min for arrivals, is one minute better
  than saying "4 minutes late" for everyone.
- **Every method shrinks big delays towards the middle.** Arrivals that
  were 60+ minutes late averaged 91 min; the predictions for them
  averaged 15–25 min. Arrivals that were on time (1.6 min) were predicted
  4–8 min. The models can tell riskier trains apart, but not which run
  of a train will be the bad one.
- **Average or median depends on what the number is for.** The median
  is closer on a typical trip (MAE, within 5 min); the average carries
  the risk of a long delay (RMSE). For a headline on a card the median
  reads better ("typically ~8 min late"), with the bars showing the
  risk.
- The bands' 25%–75% range held the actual delay 68% of the time for
  arrivals (77% for departures), against 50% if exact. Many delays are
  exactly 0 after clipping and sit on the range's lower edge, which
  inflates this; check it without ties before showing ranges in the app.
