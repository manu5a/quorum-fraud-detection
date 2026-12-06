# Quorum

Quorum looks at a card payment and tells you how likely it is to be fraud.

Every payment has a few details, like how much it was for, what time it happened, and how far it was from where the cardholder normally shops. Quorum looks at those details and gives the payment a score from 0% to 100%. The higher the score, the more suspicious the payment looks. If the score is high enough, Quorum raises an alert, which simply means "this one looks suspicious, someone should check it".

I built it to learn how a fraud detection system works from start to finish, from making the data to showing the results on a live web page. The payments in it are made up by a program. No real customer data is used.

**Live demo:** https://quorum-fraud-detection.onrender.com

The demo runs on a free server, so if nobody has used it for a while, the first load can take about a minute. Please give it a moment.

## Why I built it

When you pay with a card, the bank has a split second to decide if it was really you. If it misses a fraud, the customer loses money. If it blocks a normal payment, the customer gets stuck at the till. Fraud is also rare, so it is easy to miss. I wanted to build a simple version of this system myself and see how well it can do.

## Why it is called Quorum

A quorum is the group of people who have to agree before a decision is made. My model works the same way. It has 100 small decision trees, and each tree looks at the payment and votes. Quorum takes the average of all the votes and gives one number: the chance that the payment is fraud.

## How it works

1. **Fake payments.** I don't have real bank data, so a small Python program (`ml/simulator.py`) makes up payments. Every payment has six details: the amount, the hour of the day, how far it is from the cardholder's usual place, how many payments were made in the last 10 minutes, whether it is a new device, and whether it is a foreign payment. About 2 in 100 of the fake payments are fraud. Fraud payments are made to look riskier (for example, more often at night, far from home, on a new device).
2. **Training.** The model (`ml/train.py`) learns from 60,000 of these payments. It is a random forest from scikit-learn.
3. **Choosing the alert line.** The model gives a score between 0 and 1. I need to pick a score above which a payment is flagged. I picked it using a different set of 20,000 payments, so I am not marking my own homework.
4. **Testing.** Then I tested it on another 20,000 payments the model had never seen.
5. **The API.** A small Flask app (`ml/app.py`) takes a payment and sends back the score and whether it is flagged.
6. **The dashboard.** A web page (`web/index.html`) shows a live feed of fake payments being scored, and lets you check one yourself.

## Alerts and false alarms

These two words come up a lot, so here is what they mean.

- **Alert:** Quorum gives a payment a high score and flags it as suspicious.
- **Caught fraud:** an alert on a payment that really was fraud. This is what we want.
- **False alarm:** an alert on a payment that was actually fine. For example, a real customer on holiday abroad buys something late at night. It looks risky, but it is them. In real life, this is the customer whose card gets blocked for no reason.
- **Missed fraud:** a fraud payment that did not raise an alert. The thief gets away with it.

A good system catches as much fraud as it can without sending too many false alarms.

## What I got

I tested Quorum on 20,000 payments it had never seen before. 417 of them were fraud. Here is how it did.

| What I measured | Result | What it means |
|---|---|---|
| Recall | about 71% | Out of every 100 frauds, it catches about 71 and misses about 29. |
| Precision | about 36% | Out of every 100 alerts, about 36 are real fraud. The other 64 are false alarms. |
| F1 | 0.47 | One number that mixes the two. |

In plain numbers, that is roughly 295 of the 417 frauds caught, about 830 alerts raised in total, and about 535 of those alerts were false alarms.

I did not use accuracy, because it is misleading here. If a model said "not fraud" every single time, it would be 98% accurate and still catch nothing.

There is a trade-off. If I lower the alert line, it catches more fraud but sends more false alarms. If I raise it, there are fewer false alarms but more missed frauds. A real company would choose this based on how much each kind of mistake costs.

These results are only for my fake data. They say nothing about real-world fraud.

## Tools I used

- Python
- scikit-learn (the random forest)
- Flask (the API)
- pytest (tests)
- Gunicorn (runs the app on the server)
- Plain JavaScript, HTML and CSS (the dashboard)
- Render (hosting) and GitHub

## Run it on your computer

You need Python 3.11 or newer.

    python -m venv .venv
    source .venv/bin/activate      # on Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    python -m ml.train
    python -m pytest
    flask --app ml.app run

Then open http://127.0.0.1:5000 in your browser.

To test the API directly:

    curl -X POST http://127.0.0.1:5000/score -H "Content-Type: application/json" \
      -d '{"amount":900,"hour":3,"distance_km":1200,"txns_last_10min":6,"new_device":1,"foreign":1}'

It sends back the fraud probability and `flagged` as true or false.

## Put it online yourself (Render, free)

1. Push this folder to your own GitHub repository.
2. On render.com choose New, then Blueprint, and pick the repository. The `render.yaml` file has the settings.
3. If you make a Web Service by hand instead, use these:
   - Build command: `pip install -r requirements.txt && python -m ml.train`
   - Start command: `gunicorn ml.app:app`

## What is not done yet

Things I would like to add later: a Spring Boot service that receives payments, a MySQL database, a React dashboard, Docker, and automatic tests on every push. None of these are built yet.

## A note on how I made this

I built this with help from Claude, and I am now rebuilding it myself, line by line, so that I understand every part.

Developed by Manoj. © 2026 Manoj. All rights reserved.
