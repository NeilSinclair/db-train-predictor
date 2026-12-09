"""D22's calibration: a temperature and one bias per band on raw scores.

A frozen classifier's raw per-band scores ``z`` become probabilities

    p = softmax(z / T + b)

where ``T`` fixes overall over- or under-confidence and the biases ``b``
correct drifting base rates. Fitted by minimising log loss on days the
classifier wasn't trained on (the validation days, D29). Adding the same
number to every bias changes nothing, so the first bias is fixed at 0.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import log_softmax

from db_model.metrics import band_indices


@dataclass(frozen=True)
class Calibration:
    """A fitted temperature and per-band biases."""

    temperature: float
    biases: np.ndarray

    def apply(self, raw: np.ndarray) -> np.ndarray:
        """Turns raw scores into calibrated probabilities.

        Args:
            raw: One row per stop, one raw score per band.

        Returns:
            Probabilities, one row per stop.
        """
        return np.exp(log_softmax(raw / self.temperature + self.biases, axis=1))


def fit(raw: np.ndarray, bands: pd.Series) -> Calibration:
    """Fits the temperature and biases by minimising log loss.

    Args:
        raw: One row per stop, one raw score per band.
        bands: The band each stop ended up in.

    Returns:
        The fitted calibration.
    """
    index = band_indices(bands)
    rows = np.arange(len(index))
    k = raw.shape[1]

    def loss(params: np.ndarray) -> float:
        """Mean negative log likelihood for log T and the free biases.

        Args:
            params: log T, then biases 1 to k-1.

        Returns:
            The loss in nats.
        """
        biases = np.concatenate([[0.0], params[1:]])
        log_p = log_softmax(raw / np.exp(params[0]) + biases, axis=1)
        return float(-log_p[rows, index].mean())

    result = minimize(loss, np.zeros(k), method="L-BFGS-B")
    return Calibration(temperature=float(np.exp(result.x[0])),
                       biases=np.concatenate([[0.0], result.x[1:]]))
