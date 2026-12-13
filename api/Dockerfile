FROM python:3.11-slim

# Java JDK (gives javac + java). build-essential gives gcc/g++ for C++;
# remove that line if your playground doesn't run C++.
RUN apt-get update && apt-get install -y --no-install-recommends \
      default-jdk-headless \
      build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Replace <MODULE> with what is in YOUR current Start Command
CMD ["sh", "-c", "uvicorn <MODULE>:app --host 0.0.0.0 --port ${PORT:-10000}"]