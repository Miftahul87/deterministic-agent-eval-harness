FROM python:3.11-slim

WORKDIR /workspace

RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    patch \
    procps \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir pytest==8.3.3

# Run as unprivileged user inside sandbox
RUN useradd -m -u 1000 sandboxuser
USER sandboxuser

CMD ["pytest"]
