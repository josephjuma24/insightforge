# ─────────────────────────────────────────────────────────────
# InsightForge — Production Docker Image
# Base: Python 3.11-slim
# Exposes: 8501 (Streamlit), 8502 (healthz)
# ─────────────────────────────────────────────────────────────
FROM python:3.11-slim

LABEL maintainer="InsightForge"
LABEL description="End-to-end data analytics dashboard"

# System dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    g++ \
    libgomp1 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user for security
RUN groupadd -r appuser && useradd -r -g appuser -m appuser

# Working directory
WORKDIR /app

# Copy and install Python dependencies first (layer caching)
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY app.py .

# Create upload directory (mounted via PVC in k8s)
RUN mkdir -p /data/uploads && chown -R appuser:appuser /data /app

# Streamlit configuration
RUN mkdir -p /home/appuser/.streamlit
RUN printf '%s\n' \
    '[server]' \
    'port = 8501' \
    'headless = true' \
    'address = "0.0.0.0"' \
    'enableCORS = false' \
    'enableXsrfProtection = false' \
    'maxUploadSize = 200' \
    '' \
    '[theme]' \
    'base = "dark"' \
    'backgroundColor = "#0D1117"' \
    'secondaryBackgroundColor = "#161B22"' \
    'textColor = "#E6EDF3"' \
    'primaryColor = "#00D4B8"' \
    '' \
    '[browser]' \
    'gatherUsageStats = false' \
    > /home/appuser/.streamlit/config.toml
RUN chown -R appuser:appuser /home/appuser/.streamlit

USER appuser

# Expose ports
EXPOSE 8501 8502

# Health check using Streamlit's built-in health endpoint
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
    CMD curl -f http://localhost:8501/_stcore/health || exit 1

# Entrypoint
CMD ["streamlit", "run", "app.py", \
     "--server.port=8501", \
     "--server.address=0.0.0.0", \
     "--server.headless=true", \
     "--browser.gatherUsageStats=false"]
