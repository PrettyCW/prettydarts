FROM python:3.12-slim
WORKDIR /app
COPY requirements-dev.txt requirements.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY app.py x01.py live.py history.py analytics.py practice.py modes.py community.py ./
COPY static static
COPY tests tests
RUN python -m pytest -q
ENV PRETTYDARTS_BASE_PATH=/prettydarts
ENV PRETTYDARTS_DB=/data/prettydarts.sqlite3
CMD ["sh","-c","exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
