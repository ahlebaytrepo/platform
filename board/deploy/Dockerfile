# Built from the root of the release repository, so that the pieces come from the published roadmap.
ARG BASE=python:3.13-slim
FROM ${BASE}
# ripgrep searches the texts of the books
RUN apt-get update && apt-get install -y --no-install-recommends ripgrep && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY checklist/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY checklist/*.py checklist/*.html checklist/*.js checklist/*.txt ./
COPY site/kalam/roadmap/roadmap.json ./roadmap.json
USER 10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
