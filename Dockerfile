FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY ml ml
COPY quorum quorum
COPY web web

# Train the model while building the image, so the container starts ready to use.
RUN python -m ml.train

RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8000

# Fill an empty database with simulated history, then start the web server.
CMD ["sh", "-c", "python -m quorum.seed --if-empty && exec gunicorn 'quorum.app:create_app()' --bind 0.0.0.0:${PORT} --workers 1 --threads 4"]
