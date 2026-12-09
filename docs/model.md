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
  with predicting the overall band shares for every stop. It covers all
  six bands and punishes confident mistakes.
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
