FROM python:3.13-slim AS dependencies

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
RUN python -c "from urllib.request import urlretrieve; urlretrieve('https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem', '/usr/local/share/rds-ca.pem')"
RUN useradd --system --create-home neuroadapt \
    && install -d -o neuroadapt -g neuroadapt /home/neuroadapt/.cache

FROM dependencies AS backend
COPY alembic.ini ./
COPY alembic ./alembic
COPY neuroadapt ./neuroadapt
USER neuroadapt

CMD ["uvicorn", "neuroadapt.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

FROM dependencies AS worker
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir torch==2.9.1 torchvision==0.24.1 --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir docling==2.74.0
ENV HF_HUB_DISABLE_XET=1
COPY --from=backend /app /app
USER neuroadapt
CMD ["python", "-m", "neuroadapt.worker"]
