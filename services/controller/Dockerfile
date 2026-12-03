# carbon-controller: polls the signal and scales the forecaster Deployments.
FROM python:3.11-slim

# Print logs immediately (kubectl logs) and don't write .pyc files.
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

# Dependencies first: this layer is cached as long as requirements.txt doesn't change.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# The service code becomes the Python package /app/controller (imports like "from controller.x import y").
COPY . /app/controller/

# Don't run as root inside the container.
RUN useradd --create-home --uid 10001 app
USER 10001

EXPOSE 8000
CMD ["python", "-m", "controller.main"]
