FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY user_questions/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY user_questions/ ./user_questions/
COPY frontend/ ./frontend/

WORKDIR /app/user_questions

EXPOSE 8080

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]
