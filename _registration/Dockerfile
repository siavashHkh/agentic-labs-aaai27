FROM python:3.13-alpine
RUN addgroup -g 10001 tour && adduser -D -H -u 10001 -G tour tour \
    && install -d -m 0700 -o tour -g tour /data
WORKDIR /app
COPY registration.py /app/registration.py
USER 10001:10001
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python", "/app/registration.py"]
