FROM python:3.11-slim

WORKDIR /app
COPY satdesign/ ./satdesign/
COPY data/ ./data/
COPY web/ ./web/
COPY pyproject.toml README.md LICENSE NOTICE ./

ENV PYTHONUNBUFFERED=1
EXPOSE 8786

CMD ["python3", "-m", "satdesign.server", "--host", "0.0.0.0", "--port", "8786"]
