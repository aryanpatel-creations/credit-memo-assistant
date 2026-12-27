# Optional. Plain Python in a virtual environment is the main way to run this project.
# NOTE: written for this project but not built by its author; test it before relying on it.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr poppler-utils \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd -m appuser && chown -R appuser /app
USER appuser
ENV CM_HOST=0.0.0.0
EXPOSE 5000
CMD ["python", "webapp.py"]
