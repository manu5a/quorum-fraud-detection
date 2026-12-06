"""Exports the trained forest so the browser preview can run the same model."""
import json
from pathlib import Path

import joblib


def export() -> dict:
    bundle = joblib.load(Path(__file__).parent / "model.joblib")
    trees = []
    for est in bundle["model"].estimators_:
        t = est.tree_
        nodes = []
        for i in range(t.node_count):
            if t.children_left[i] == -1:
                v = t.value[i][0]
                nodes.append([round(float(v[1] / v.sum()), 5)])
            else:
                nodes.append([int(t.feature[i]), float(t.threshold[i]),
                              int(t.children_left[i]), int(t.children_right[i])])
        trees.append(nodes)
    return {"threshold": bundle["threshold"], "trees": trees}


if __name__ == "__main__":
    print(json.dumps(export(), separators=(",", ":")))
