# alice-tts — Phonon 40m Multilingual text-to-speech over the Wyoming protocol.
# CPU only: the ptts runtime is Rust, needs no PyTorch and no GPU.
FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

# Model and voice cache (Hugging Face downloads), mounted as a volume.
ENV HF_HOME=/data/hf
RUN mkdir -p /data/hf

EXPOSE 10200

CMD ["python", "-m", "app.main"]
