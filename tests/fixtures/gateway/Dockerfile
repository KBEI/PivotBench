FROM python:3.12-alpine

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app
COPY lab.py /app/lab.py

CMD ["python", "/app/lab.py", "gateway"]
