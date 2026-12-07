"""SHAP explanations: how much each of the six details moved the fraud score."""

import numpy as np
import shap
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression


def _positive_class(values):
    """Different model types give SHAP values in different shapes. We want
    one row of numbers per transaction, for the 'fraud' class."""
    if isinstance(values, list):
        values = values[-1]
    values = np.asarray(values)
    if values.ndim == 3:
        values = values[:, :, -1]
    return values


class Explainer:
    def __init__(self, model, background):
        self.model = model
        final = model[-1] if hasattr(model, "steps") else model
        if isinstance(final, (RandomForestClassifier, GradientBoostingClassifier)):
            self.kind = "tree"
            self.unit = "probability" if isinstance(final, RandomForestClassifier) else "log-odds"
            self._explainer = shap.TreeExplainer(final)
        elif isinstance(final, LogisticRegression):
            self.kind = "linear"
            self.unit = "log-odds"
            self._pre = model[:-1]
            self._explainer = shap.LinearExplainer(final, self._pre.transform(background))
        else:
            raise TypeError(f"No explainer for {type(final).__name__}")

    def explain(self, X):
        """Return (base_values, contributions). base + sum(contributions) is
        the model's raw output for each row."""
        X = np.asarray(X, dtype=float)
        if self.kind == "linear":
            X = self._pre.transform(X)
        contrib = _positive_class(self._explainer.shap_values(X))
        base = float(np.atleast_1d(self._explainer.expected_value)[-1])
        return np.full(len(X), base), contrib
