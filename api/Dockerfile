FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt

COPY alembic.ini ./
COPY merchantmind ./merchantmind
COPY migrations ./migrations
COPY tests ./tests

CMD ["uvicorn", "merchantmind.main:app", "--host", "0.0.0.0", "--port", "8000"]
