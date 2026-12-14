FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 TZ=Europe/Amsterdam
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY leavetime.py server.py auth.py pages.py settings.py config.example.toml ./
VOLUME ["/config", "/data"]
EXPOSE 8080
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers", "--forwarded-allow-ips=*"]