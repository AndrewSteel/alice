FROM python:3.12-slim

# LibreOffice (text, spreadsheet, presentation) converts every MS Office / OpenDocument variant to PDF;
# DejaVu/Liberation fonts for documents, text previews and mail cards; tini as PID 1.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libreoffice-writer-nogui libreoffice-calc-nogui libreoffice-impress-nogui \
        fonts-dejavu-core fonts-liberation tini \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

# LibreOffice needs a writable HOME when running as the NAS account without passwd entry
ENV HOME=/tmp

# tini as PID 1 reaps orphaned children of LibreOffice (gpg helpers, killed soffice.bin)
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8021"]
