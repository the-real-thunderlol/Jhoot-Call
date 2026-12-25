FROM python:3.11-slim
WORKDIR /app
COPY controller/requirements.txt .
RUN pip install --no-cache-dir --default-timeout=300 --retries 10 -r requirements.txt
COPY content /content
COPY controller/slots.py controller/controller.py ./
CMD ["python", "-u", "controller.py"]
