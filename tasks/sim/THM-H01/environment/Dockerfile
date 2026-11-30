FROM python:3.12-slim
RUN pip install --no-cache-dir numpy==2.2.* scipy==1.15.*
WORKDIR /app
COPY controller_template.py /app/controller_template.py
COPY devsim /app/devsim
