FROM python:3.11-slim

# Instalar ffmpeg y dependencias básicas
RUN apt-get update && apt-get install -y \
    ffmpeg \
    build-essential \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

COPY . /app

CMD ["python", "main.py"]
