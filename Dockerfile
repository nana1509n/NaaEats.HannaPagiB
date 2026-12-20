# Image dasar yang minimal
FROM python:3.13-slim
# Folder kerja di dalam container
WORKDIR /app
# Install dependency
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Salin source code
COPY app.py .
COPY templates ./templates
# Buat user non-root, hanya folder data yang boleh ditulis
RUN useradd --system --uid 10001 naa && mkdir data && chown naa data
USER naa
EXPOSE 5000
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "1", "app:app"]
