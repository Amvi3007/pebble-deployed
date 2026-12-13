
FROM python:3.11-slim

# Install Java (JDK with javac) and C++ (g++) compilers for the code playground
RUN apt-get update && apt-get install -y --no-install-recommends \
      default-jdk-headless \
      build-essential \
    && rm -rf /var/lib/apt/lists/* \
    && python3 --version \
    && javac -version \
    && java -version \
    && g++ --version

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PYTHONUNBUFFERED=1

EXPOSE 10000

CMD ["sh", "-c", "uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-10000}"]
