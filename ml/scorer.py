"""Loads the saved model and scores transactions."""

from pathlib import Path

import joblib
import numpy as np

from ml.explain import Explainer
from ml.simulator import FEATURES


class ModelNotFoundError(RuntimeError):
    pass


class Scorer:
    def __init__(self, model_dir):
        path = Path(model_dir) / "model.joblib"
        if not path.exists():
            raise ModelNotFoundError(f"No trained model at {path}. Run:  python -m ml.train")
        bundle = joblib.load(path)
        self.name = bundle["name"]
        self.model = bundle["model"]
        self.threshold = float(bundle["threshold"])
        self.run_id = bundle["run_id"]
        self.explainer = Explainer(self.model, bundle["background"])

    @staticmethod
    def _matrix(rows):
        return np.array([[r[f] for f in FEATURES] for r in rows], dtype=float)

    def probabilities(self, rows):
        return self.model.predict_proba(self._matrix(rows))[:, 1]

    def explain(self, rows):
        """One dict per row: base value, unit and a contribution per feature."""
        X = self._matrix(rows)
        base, contrib = self.explainer.explain(X)
        return [
            {
                "unit": self.explainer.unit,
                "base_value": round(float(b), 4),
                "contributions": [
                    {
                        "feature": f,
                        "value": float(X[i, j]),
                        "contribution": round(float(c[j]), 4),
                    }
                    for j, f in enumerate(FEATURES)
                ],
            }
            for i, (b, c) in enumerate(zip(base, contrib, strict=True))
        ]
