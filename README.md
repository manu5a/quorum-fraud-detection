# Quorum: Card Fraud Detection

Flags suspicious card transactions. All data is **synthetic**.

**Why "Quorum"?** A quorum is the group that must agree before a decision is made. The model is a random forest of 100 decision trees, and their votes are averaged into one fraud score for each payment.

## Design
simulator -> Spring Boot ingest -> Flask scoring API -> MySQL -> React live dashboard

| Part | Status |
|---|---|
| Transaction simulator (Python) | Built |
| Model (scikit-learn random forest) | Built |
| Scoring API (Flask) | Built |
| Dashboard (plain JavaScript, served by Flask) | Built |
| Ingest service (Spring Boot, MySQL) | Planned |
| Live dashboard (React) | Planned |
| Docker, CI, deployment | Planned |

## Run (Python 3.11+)
    python -m venv .venv
    source .venv/bin/activate      # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    python -m ml.train
    python -m pytest
    flask --app ml.app run        # then open http://127.0.0.1:5000

Try it:

    curl -X POST http://127.0.0.1:5000/score -H "Content-Type: application/json" \
      -d '{"amount":900,"hour":3,"distance_km":1200,"txns_last_10min":6,"new_device":1,"foreign":1}'

## Results (20,000 synthetic test transactions, 417 fraud)
| Precision | Recall | F1 |
|---|---|---|
| 0.356 | 0.707 | 0.474 |

The alert threshold is chosen on a separate validation set to maximise F1.
These numbers describe the simulator only, not real-world fraud.

## Deploy (Render, free tier)
1. Push this folder to a GitHub repository.
2. On render.com choose New > Blueprint (or Web Service) and select the repository.
3. If you create a Web Service by hand, use:
   - Build command: `pip install -r requirements.txt && python -m ml.train`
   - Start command: `gunicorn ml.app:app`
4. Open the URL Render gives you. The free tier sleeps when idle, so the first load can take about a minute.
