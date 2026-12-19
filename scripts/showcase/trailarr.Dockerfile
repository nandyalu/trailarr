# Trailarr from the dev source, for the showcase video.
# The image holds the dependencies; compose mounts backend/ and frontend-build/
# read-only, so a code change needs only a restart, not a rebuild.
FROM nandyalu/python-ffmpeg:latest
COPY backend/.python-version backend/pyproject.toml backend/uv.lock /app/backend/
RUN cd /app/backend && uv pip install --no-cache --tls-ca-store system --system -r pyproject.toml
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ="Etc/UTC" \
    APP_NAME="Trailarr" \
    APP_MODE="Docker" \
    APP_PORT=7889 \
    APP_DATA_DIR="/config" \
    PUID=1000 \
    PGID=1000 \
    APP_VERSION=0.15.0 \
    PYTHONPATH=/app/backend
COPY assets /app/assets
COPY scripts /app/scripts
RUN find /app/scripts -name "*.sh" -type f -exec chmod +x {} \; && chmod -R 755 /app
# The container uses the host network. This host has IPv6 but no IPv6 route to
# YouTube, and Python does not fall back to IPv4, so prefer IPv4.
RUN echo "precedence ::ffff:0:0/96  100" >> /etc/gai.conf
ENTRYPOINT ["/app/scripts/entrypoint.sh"]
