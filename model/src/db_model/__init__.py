"""Trains the delay-band model on the laptop (D28).

The steps, each its own module:

1. ``pull``: streams compact extracts of the VPS's nightly backup copy to
   ``data/model/`` (``extract`` is the script that runs on the VPS).
2. ``load``: loads the extracts into a local DuckDB file.
3. ``features``: builds one labelled row per arrival and per departure,
   with features known a day ahead (D22, D27).
"""

from pathlib import Path

# The repository's data folder, which git ignores.
DATA_DIR = Path(__file__).resolve().parents[3] / "data" / "model"
