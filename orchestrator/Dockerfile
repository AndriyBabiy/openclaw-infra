FROM python:3.12-slim

WORKDIR /app

COPY orchestrator/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY orchestrator/ .
COPY seo-agents/ /app/seo-agents/
COPY marketing-agents/ /app/marketing-agents/

EXPOSE 8901

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8901"]
