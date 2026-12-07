"""The three candidate models Quorum compares."""

import numpy as np
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler

# amount and distance_km are very skewed (a few huge values), which hurts a
# linear model, so we take log(1 + x) of those two columns before scaling.
LOG_COLUMNS = [0, 2]


def log_skewed(X):
    X = np.array(X, dtype=float, copy=True)
    X[:, LOG_COLUMNS] = np.log1p(X[:, LOG_COLUMNS])
    return X


def build_candidates():
    return {
        "Random Forest": RandomForestClassifier(n_estimators=100, min_samples_leaf=5, random_state=0),
        "Logistic Regression": make_pipeline(
            FunctionTransformer(log_skewed),
            StandardScaler(),
            LogisticRegression(max_iter=1000),
        ),
        "Gradient Boosting": GradientBoostingClassifier(n_estimators=100, max_depth=3, random_state=0),
    }
