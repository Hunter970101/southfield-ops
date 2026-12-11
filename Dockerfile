FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
# Pass --build-arg PIP_INDEX_URL=<mirror> where PyPI is slow.
ARG PIP_INDEX_URL=https://pypi.org/simple
RUN pip install --no-cache-dir -i "$PIP_INDEX_URL" -r requirements.txt
COPY . .

# Sandboxes live here; they are throwaway copies of the demo database.
ENV SOUTHFIELD_VAR=/tmp/southfield
# Without a model key the scripted stand-in drives the chat. To use a model, pass
# SOUTHFIELD_PROVIDER and SOUTHFIELD_API_KEY at run time, e.g. docker run --env-file .env
# (see README). SOUTHFIELD_MONTHLY_USD caps Claude API spend (default 20).
EXPOSE 8080
# Hosts such as Render pass the port in $PORT; 8080 otherwise.
CMD ["sh", "-c", "exec uvicorn server.app:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips='*'"]
