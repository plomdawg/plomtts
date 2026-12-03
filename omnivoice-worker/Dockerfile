FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# CUDA 12.8 wheels bundle their own CUDA runtime; the host only needs an NVIDIA driver.
ARG TORCH_INDEX=https://download.pytorch.org/whl/cu128
RUN pip install --no-cache-dir torch==2.8.0 torchaudio==2.8.0 --index-url ${TORCH_INDEX}

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Triton (used by OmniVoice's GPU kernels) builds a small C helper at first use.
# Separate layer so changes here don't invalidate the big torch layer above.
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/*

COPY app.py .

# Model weights download to the HF cache on first start; mount /cache to keep them
# (and the encoded voice prompts) across restarts.
ENV HF_HOME=/cache/huggingface \
    TRITON_CACHE_DIR=/cache/triton \
    OMNIVOICE_CACHE_DIR=/cache/prompts
VOLUME /cache

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=10s --start-period=600s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=5)"

CMD ["python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
