FROM python:3.11-slim
WORKDIR /app
COPY . /app
EXPOSE 8765
# Production air-gapped mode: pair with docker-compose internal-only network (no default gateway)
CMD ["python3", "server.py", "--host", "0.0.0.0", "--port", "8765"]
