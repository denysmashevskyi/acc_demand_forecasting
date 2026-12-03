# loadgen: steady request stream; counts errors to prove zero-downtime switches.
FROM python:3.11-slim

# Print logs immediately (kubectl logs) and don't write .pyc files.
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

# Dependencies first: this layer is cached as long as requirements.txt doesn't change.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# The service code becomes the Python package /app/loadgen (imports like "from loadgen.x import y").
COPY . /app/loadgen/

# Don't run as root inside the container.
RUN useradd --create-home --uid 10001 app
USER 10001

EXPOSE 8000
CMD ["python", "-m", "loadgen.main"]
