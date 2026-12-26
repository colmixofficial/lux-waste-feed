FROM python:3.13-alpine
WORKDIR /app
COPY build.py extras.py server.py calendars.json ./
RUN mkdir /cache && chown nobody /cache
USER nobody
ENV HOST=0.0.0.0 CACHE_DIR=/cache PYTHONDONTWRITEBYTECODE=1
HEALTHCHECK --interval=60s --timeout=5s CMD wget -qO /dev/null http://127.0.0.1:8080/waste/health
CMD ["python", "server.py"]
