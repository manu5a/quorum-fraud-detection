# Quorum

Quorum looks at a card payment and tells you how likely it is to be fraud.

Every payment has a few details, like how much it was for, what time it happened, and how far it was from where the cardholder normally shops. Quorum looks at those details and gives the payment a score from 0% to 100%. The higher the score, the more suspicious it looks. If the score is high enough, Quorum raises an **alert**, which simply means "this one looks suspicious, someone should check it".

Version 2 goes further than a score. Every payment is saved in a database, every alert can be reviewed by an investigator, and every score comes with an explanation of why the model gave it.

I built this to learn how a fraud detection system works from start to finish. The payments in it are made up by a program. No real customer data is used.

**Live demo:** https://quorum-fraud-detection.onrender.com

The demo runs on a free server, so if nobody has used it for a while, the first load can take about a minute.

## What is new in version 2

- **Three models are compared**, not one: Random Forest, Logistic Regression and Gradient Boosting. The best one is picked automatically.
- **Every score is explained** with SHAP. You can see which details pushed the score up or down.
- **A real database.** Payments, alerts and model results are stored in SQLite on your computer, or PostgreSQL online.
- **Fraud investigation.** Each alert has a status (New, Under Review, Confirmed Fraud, False Positive), an investigator, and notes.
- **A bigger dashboard** with charts, a transaction history you can search and filter, an alerts page, and a page that shows how good the model is.
- **A documented API** with its own page at `/docs`, input checks, clear error messages and a rate limit.
- **Tests, code checks, Docker and automatic checks on GitHub** before anything is deployed.

## Why I built it

When you pay with a card, the bank has a split second to decide if it was really you. If it misses a fraud, the customer loses money. If it blocks a normal payment, the customer gets stuck at the till. Fraud is also rare, so it is easy to miss.

Banks already have systems like this, and much better ones. I did not build Quorum to replace them. I built it to show that I can build one myself and understand how it works inside.

## Why it is called Quorum

A quorum is the group of people who have to agree before a decision is made. The first version of my model worked the same way: 100 small decision trees that each voted, and the average of the votes was the score. That idea gave the project its name.

In version 2 the model is chosen by the numbers instead. Read the next sections to see what that means for the name.

## How it works

1. **Fake payments.** `ml/simulator.py` makes up payments. Each one has six details: the amount, the hour of the day, how far it is from the cardholder's usual place, how many payments were made in the last 10 minutes, whether it is a new device, and whether it is foreign. About 2 in 100 are fraud, and fraud payments are made to look riskier.
2. **Training.** `ml/train.py` trains three models on 60,000 payments.
3. **Choosing the model.** The three models are compared on a second set of 20,000 payments. The one with the best PR-AUC on that set is selected. PR-AUC is a score that suits rare events like fraud.
4. **Choosing the alert line.** For the selected model, the alert line (the score above which a payment is flagged) is the one that gives the best F1 on the same second set.
5. **Testing.** Everything is then measured once on a third set of 20,000 payments the models never saw. The test set is never used to choose anything.
6. **Scoring.** The Flask app scores a payment, saves it, explains the score, and opens an alert if the score is above the alert line.
7. **Risk levels.** An alert is Low, Medium or High risk. These are measured against the alert line: up to double the line is Low, up to about four times is Medium, above that is High. (They are capped so that a very high line still has room for all three.)

## What I got

I tested on 20,000 payments the models had never seen. 417 of them were fraud.

| Model | Precision | Recall | F1 | ROC-AUC | PR-AUC (test) |
|---|---|---|---|---|---|
| Random Forest | 35.6% | 70.7% | 0.473 | 0.867 | 0.293 |
| **Logistic Regression (selected)** | 35.8% | 71.2% | 0.477 | 0.870 | 0.279 |
| Gradient Boosting | 35.5% | 69.8% | 0.470 | 0.865 | 0.271 |

The selected model caught 297 of the 417 frauds, raised about 830 alerts in total, and about 530 of those were false alarms.

Here is the honest part: **the three models are basically tied.** Logistic Regression won on the validation set by a small margin, and on the test set the random forest is slightly ahead on PR-AUC. This is because my fake data is simple, and the fraud is made to follow simple patterns that even a basic model can find. A real dataset would be harder, and the differences would be bigger. I kept the selection rule fair instead of choosing the model I liked best.

If you want the 100-tree forest anyway (for example, to match the name), train it like this:

    python -m ml.train --model "Random Forest"

Some words used above:

- **Alert:** a payment the model flagged as suspicious.
- **False alarm:** an alert on a payment that was actually fine, for example a real customer on holiday abroad. In real life, this is the customer whose card gets blocked for no reason.
- **Missed fraud:** a fraud payment that did not raise an alert.
- **Precision:** of all the alerts, how many were real fraud.
- **Recall:** of all the real frauds, how many were caught.

I did not use accuracy, because it is misleading here. A model that says "not fraud" every time would be 98% accurate and catch nothing.

These results are for my fake data only. They say nothing about real-world fraud.

## The pages

| Page | What it shows |
|---|---|
| Dashboard (`/`) | How many payments were checked, how many were suspicious, charts over time, recent alerts, model performance. Has a date filter. |
| Live scoring (`/live`) | Score a payment you type in, or watch simulated payments arrive. |
| Transactions (`/history`) | Every payment, with search, filters, sorting and pages. Click one to see why it got its score. |
| Fraud alerts (`/fraud-alerts`) | Review alerts, change the status, assign an investigator, add notes. |
| Model (`/model`) | The three models side by side, PR and ROC curves, the confusion matrix and feature importance. |
| API docs (`/docs`) | Every API route, with a "try it out" button. |

## The API

| Route | What it does |
|---|---|
| `POST /score` | Score a payment, save it, and open an alert if needed |
| `GET /transactions` | List payments (search, filters, sorting, pages) |
| `GET /transactions/<id>` | One payment with its explanation |
| `GET /alerts` | List alerts |
| `GET /alerts/<id>` | One alert |
| `PATCH /alerts/<id>` | Change status, investigator or notes |
| `GET /metrics` | The saved model results |
| `GET /stats` | Numbers for the dashboard |
| `GET /health` | Is the app, the database and the model working |

A bad request gets a clear message and a `422` status, and nothing is saved. Too many requests in a minute get a `429`.

Try it:

    curl -X POST http://127.0.0.1:5000/score -H "Content-Type: application/json" \
      -d '{"amount":900,"hour":3,"distance_km":1200,"txns_last_10min":6,"new_device":1,"foreign":1}'

## Tools I used

| Part | Tool |
|---|---|
| Language | Python |
| Models | scikit-learn |
| Explanations | SHAP |
| Web app and API | Flask |
| Database | SQLAlchemy, with SQLite or PostgreSQL |
| Pages and charts | HTML, CSS, JavaScript, Plotly |
| API docs | OpenAPI and Swagger UI |
| Tests | pytest |
| Code checks | Ruff |
| Packaging | Docker and Docker Compose |
| Automatic checks | GitHub Actions |
| Hosting | Render |

## Run it on your computer

You need Python 3.12 or newer.

    python -m venv .venv
    source .venv/bin/activate      # on Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    python -m ml.train             # trains the three models, takes under a minute
    python -m quorum.seed          # fills the database with 30 days of fake history
    flask --app quorum.app run

Then open http://127.0.0.1:5000. The database is a file called `quorum.db`. Settings are read from environment variables, and `.env.example` lists all of them.

### With Docker and PostgreSQL

    docker compose up --build

Then open http://localhost:8000. This starts PostgreSQL and the app together.

### Tests and code checks

    pip install -r requirements-dev.txt
    pytest
    ruff check .
    ruff format --check .

The tests use a temporary SQLite database. To run them on PostgreSQL as well:

    TEST_DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/test_db pytest

On every push, GitHub Actions runs the code checks, the tests on SQLite, the tests on PostgreSQL, and a Docker build.

## Put it online (Render, free)

1. Push this folder to your own GitHub repository.
2. On render.com choose New, then Blueprint, and pick the repository. `render.yaml` creates the web app and a PostgreSQL database.
3. Render only deploys after the GitHub checks pass.

Two things to know about the free plan. The free PostgreSQL database on Render is **deleted 30 days after it is created**, so the demo's history disappears then, and you need to create a new one. The app fills an empty database with fake history each time it starts, so nothing important is lost. And the free web server falls asleep when nobody visits it.

## What is not done yet

- The data is fake. There is no real bank data in this project.
- There is no login, so anyone can change an alert. A real system would need accounts and roles.
- The rate limit is kept in memory, so it works for one server only.
- The Docker build and the Render deploy of version 2 have not been tested by me yet. The tests, the code checks and the PostgreSQL run were.

## A note on how I made this

I built this with help from Claude, and I am rebuilding the core of it myself, line by line, so that I understand every part.

Developed by Manoj. © 2026 Manoj. All rights reserved.
