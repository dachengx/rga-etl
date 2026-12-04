FROM python:3.11-slim

WORKDIR /app

# Only the MQTT and database dependencies are needed, not the full rga_etl dependencies
RUN pip install --no-cache-dir \
    paho-mqtt==2.1.0 \
    sqlalchemy==2.0.44 \
    mysql-connector-python==9.5.0 \
    python-dotenv==1.1.0

COPY rga_etl/__init__.py ./rga_etl/
COPY rga_etl/databases/ ./rga_etl/databases/
COPY rga_etl/pc_plc/__init__.py rga_etl/pc_plc/topics.py rga_etl/pc_plc/sc_recorder.py ./rga_etl/pc_plc/

STOPSIGNAL SIGINT

CMD ["python", "-u", "-m", "rga_etl.pc_plc.sc_recorder"]
