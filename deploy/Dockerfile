FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py serve.py ./
COPY templates ./templates
COPY static ./static
COPY android/LectorBateria.apk ./android/LectorBateria.apk

ENV PORT=8000 \
    BATTERY_DB=/datos/baterias.db \
    PYTHONUNBUFFERED=1

VOLUME ["/datos"]
EXPOSE 8000

CMD ["python", "serve.py"]
