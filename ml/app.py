"""Scoring API: POST /score with one transaction, get a fraud probability."""
import math
from pathlib import Path

import joblib
from flask import Flask, jsonify, request, send_file

from ml.simulator import FEATURES

app = Flask(__name__)
bundle = joblib.load(Path(__file__).parent / "model.joblib")


@app.get("/")
def dashboard():
    return send_file(Path(__file__).parent.parent / "web" / "index.html")


@app.get("/health")
def health():
    return jsonify(status="ok")


@app.post("/score")
def score():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="send a JSON object"), 400
    bad = [
        f for f in FEATURES
        if not isinstance(body.get(f), (int, float)) or not math.isfinite(body[f]) or body[f] < 0
    ]
    if bad:
        return jsonify(error="missing or invalid fields", fields=bad), 400
    prob = float(bundle["model"].predict_proba([[body[f] for f in FEATURES]])[0, 1])
    return jsonify(fraud_probability=round(prob, 4), flagged=prob >= bundle["threshold"])
