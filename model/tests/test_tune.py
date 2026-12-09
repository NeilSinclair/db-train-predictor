"""Tests for the tuning search."""

from test_trees import SMALL, made_up

from db_model import trees, tune


def test_candidates_start_with_the_current_settings_and_never_repeat():
    settings = tune.candidates(trials=10)
    assert len(settings) == 10
    assert settings[0] == {**trees.PARAMS, "max_features": 1.0}
    shapes = [tuple(s[k] for k in tune.GRID) for s in settings]
    assert len(set(shapes)) == 10
    assert all(s["learning_rate"] == trees.PARAMS["learning_rate"] for s in settings)


def test_candidates_are_the_same_for_the_same_seed():
    assert tune.candidates(seed=3) == tune.candidates(seed=3)


def test_tune_ranks_settings_on_the_validation_days_only():
    frame = made_up(8000, 4)
    settings = [{**SMALL, "max_leaf_nodes": 7, "max_features": 1.0},
                {**SMALL, "max_leaf_nodes": 3, "max_features": 0.5}]
    table = tune.tune(frame, settings)
    assert len(table) == 2
    assert table["log_loss"].is_monotonic_increasing
    assert set(table.columns) >= {"max_leaf_nodes", "iterations", "seconds", "log_loss", "auc_late"}
    assert (table["auc_late"] > 0.6).all()


def test_tune_never_trains_or_scores_on_the_test_days(monkeypatch):
    frame = made_up(8000, 5)
    split = tune.make_split(frame["day"])
    seen = []
    real_fit = trees.fit

    def recording_fit(train, valid, params):
        """Records the days handed to training, then trains as usual."""
        seen.extend(train["day"])
        seen.extend(valid["day"])
        return real_fit(train, valid, params)

    monkeypatch.setattr(trees, "fit", recording_fit)
    tune.tune(frame, [{**SMALL, "max_features": 1.0}])
    assert max(seen) < split.test[0]
