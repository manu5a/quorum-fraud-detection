import json
import warnings

import numpy as np
import pytest

from ml.explain import Explainer
from ml.models import build_candidates, log_skewed
from ml.scorer import ModelNotFoundError, Scorer
from ml.simulator import FEATURES, generate
from ml.train import to_arrays, train

from .conftest import CALM, RISKY


def test_simulator_is_repeatable():
    assert generate(200, seed=1) == generate(200, seed=1)
    assert generate(200, seed=1) != generate(200, seed=2)


def test_simulator_fraud_rate_is_about_two_percent():
    rows = generate(20_000, seed=5)
    rate = sum(r["is_fraud"] for r in rows) / len(rows)
    assert 0.014 < rate < 0.026


def test_training_compares_three_models(model_dir):
    metrics = json.loads((model_dir / "metrics.json").read_text())
    assert set(metrics["models"]) == {"Random Forest", "Logistic Regression", "Gradient Boosting"}
    for result in metrics["models"].values():
        for key in ("precision", "recall", "f1", "roc_auc", "pr_auc", "validation_pr_auc"):
            assert 0 <= result[key] <= 1
        cm = result["confusion_matrix"]
        assert cm["tn"] + cm["fp"] + cm["fn"] + cm["tp"] == metrics["test_rows"]
        assert cm["tp"] + cm["fn"] == metrics["test_fraud_rows"]
        assert len(result["curves"]["pr"]["precision"]) == len(result["curves"]["pr"]["recall"])
        assert len(result["curves"]["roc"]["fpr"]) == len(result["curves"]["roc"]["tpr"])


def test_selection_uses_validation_not_test(model_dir):
    metrics = json.loads((model_dir / "metrics.json").read_text())
    best = max(metrics["models"], key=lambda n: metrics["models"][n]["validation_pr_auc"])
    assert metrics["selected"] == best


def test_feature_importance_covers_every_feature_in_order(model_dir):
    items = json.loads((model_dir / "metrics.json").read_text())["feature_importance"]
    assert {i["feature"] for i in items} == set(FEATURES)
    values = [i["importance"] for i in items]
    assert values == sorted(values, reverse=True)


def test_model_can_be_chosen_by_hand(tmp_path):
    metrics = train(
        tmp_path, n_train=4_000, n_val=2_000, n_test=2_000, importance_rows=50, force_model="Random Forest"
    )
    assert metrics["selected"] == "Random Forest"
    assert Scorer(tmp_path).name == "Random Forest"


def test_unknown_model_name_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="Unknown model"):
        train(tmp_path, n_train=500, n_val=500, n_test=500, importance_rows=10, force_model="Magic")


def test_missing_model_gives_a_clear_error(tmp_path):
    with pytest.raises(ModelNotFoundError, match="python -m ml.train"):
        Scorer(tmp_path)


def test_scorer_ranks_risky_above_calm(model_dir):
    scorer = Scorer(model_dir)
    risky, calm = scorer.probabilities([RISKY, CALM])
    assert risky >= scorer.threshold > calm
    assert 0 <= calm < risky <= 1


def test_explanation_has_one_entry_per_feature(model_dir):
    scorer = Scorer(model_dir)
    explanation = scorer.explain([RISKY])[0]
    assert [c["feature"] for c in explanation["contributions"]] == FEATURES
    assert explanation["unit"] in ("log-odds", "probability")


@pytest.mark.parametrize("name", ["Random Forest", "Logistic Regression", "Gradient Boosting"])
def test_shap_contributions_add_up_to_the_model_output(name):
    """base value + the six contributions must equal what the model really outputs."""
    X, y = to_arrays(generate(3_000, seed=11))
    model = build_candidates()[name].fit(X, y)
    explainer = Explainer(model, X[:50])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        base, contrib = explainer.explain(X[:25])
    explained = base + contrib.sum(axis=1)
    if explainer.unit == "probability":
        actual = model.predict_proba(X[:25])[:, 1]
    else:
        actual = model.decision_function(X[:25])
    np.testing.assert_allclose(explained, actual, atol=1e-4)


def test_log_transform_does_not_change_its_input():
    X = np.array([[100.0, 3, 50.0, 1, 0, 0]])
    before = X.copy()
    out = log_skewed(X)
    np.testing.assert_array_equal(X, before)
    assert out[0, 0] == pytest.approx(np.log1p(100.0))
