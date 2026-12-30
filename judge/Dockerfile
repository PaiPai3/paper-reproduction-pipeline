FROM python:3.11-slim
RUN python -m pip install --no-cache-dir numpy==1.26.4
USER 65534:65534
WORKDIR /tmp
CMD ["python", "-B", "-P", "-"]
