FROM python:3.12-slim AS base
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY competitions.py seasons.py linked.py app.py x01.py live.py history.py analytics.py practice.py modes.py community.py backup_db.py qa_runtime.py prod_backup.py activity.py ./
COPY static static

FROM base AS qa
COPY requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt 'playwright>=1.50,<2'
COPY tests tests
COPY qa qa
RUN python -m pytest -q -s tests
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && rm -rf /var/lib/apt/lists/*
RUN python -m playwright install --with-deps chromium webkit
RUN PYTHONPATH=/app:/app/tests python -m pytest -q -s qa/test_browser.py && touch /tmp/qa-passed

FROM base AS runtime
COPY --from=qa /tmp/qa-passed /app/qa-passed
ENV PRETTYDARTS_BASE_PATH=/prettydarts
ENV PRETTYDARTS_DB=/data/prettydarts.sqlite3
CMD ["sh","-c","exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
