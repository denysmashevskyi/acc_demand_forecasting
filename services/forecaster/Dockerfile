# Forecaster API (one image; MODEL_PROFILE=full|eco picks the model).
FROM python:3.11-slim

# Print logs immediately (kubectl logs) and don't write .pyc files.
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

# Dependencies first: this layer is cached as long as requirements.txt doesn't change.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# The service code becomes the Python package /app/forecaster (imports like "from forecaster.x import y").
COPY . /app/forecaster/

# Don't run as root inside the container.
RUN useradd --create-home --uid 10001 app
USER 10001

EXPOSE 8000
CMD ["uvicorn", "forecaster.app:build", "--factory", "--host", "0.0.0.0", "--port", "8000"]
