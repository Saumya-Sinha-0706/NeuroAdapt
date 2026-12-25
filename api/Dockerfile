FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY alembic.ini ./
COPY alembic ./alembic
COPY neuroadapt ./neuroadapt
RUN useradd --system --create-home neuroadapt
USER neuroadapt

CMD ["uvicorn", "neuroadapt.main:app", "--host", "0.0.0.0", "--port", "8000"]
