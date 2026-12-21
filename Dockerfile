# Factory Infrastructure AI - the website. Uses only the Python standard library: nothing to pip install.
FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 DATA_DIR=/data
WORKDIR /app
COPY . .
RUN useradd --create-home app && mkdir -p /data && chown -R app /data /app
USER app
EXPOSE 8765
# PORT is set by the hosting service; FACTORY_USERS must be set as a secret (see docs/DEPLOY.md)
CMD ["python", "-m", "scripts.serve_reports", "--public"]
