FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# Sandboxes live here; they are throwaway copies of the demo database.
ENV SOUTHFIELD_VAR=/tmp/southfield
# Set ANTHROPIC_API_KEY at deploy time to let Claude drive the chat; without it
# the scripted stand-in does. SOUTHFIELD_MONTHLY_USD caps model spend (default 20).
EXPOSE 8080
CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers"]
