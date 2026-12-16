"""Subscribe to the PLC status topics and save them to the slow control database.

Every message of the analog topics (pressures, mass flow controller, pumps, temperatures and
cryocooler readings) is saved, while the valve states and the cryocooler state are saved only when
they change, and once each time the recorder starts. Rows are queued and inserted in batches; while
the database is unreachable they are kept (up to SC_MAX_PENDING rows) and retried.

When the PLC fails to read a device it publishes an unphysical value (IO_ERROR_VALUES), which is
saved as is; the start and end of each such run of errors is logged.

Rows of the analog tables older than SC_DOWNSAMPLE_AFTER_DAYS are thinned to one row per
SC_DOWNSAMPLE_INTERVAL seconds. The tables saved only on change are never downsampled.

"""

import os
import json
import math
import time
import threading
import datetime as dt
from collections import deque

import paho.mqtt.client as mqtt
from sqlalchemy import Boolean, Integer, delete, func, insert, select, update
from sqlalchemy.exc import SQLAlchemyError

from rga_etl.databases.slow_control import (
    DownsampleProgress,
    MFCReading,
    PTReading,
    PumpReading,
    TCReading,
    TCStatus,
    TEReading,
    ValveState,
    tag_columns,
)
from rga_etl.databases.utils import init_slow_control_engine
from rga_etl.pc_plc.topics import (
    MONITOR_BPTP,
    MONITOR_MFC,
    MONITOR_PT,
    MONITOR_PV,
    MONITOR_TC,
    MONITOR_TCSTS,
    MONITOR_TE,
)

# -------------------------
# Config
# -------------------------
MQTT_BROKER = os.getenv("MQTT_BROKER", "mosquitto")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
FLUSH_INTERVAL = float(os.getenv("SC_FLUSH_INTERVAL", "5"))  # seconds between inserts
MAX_PENDING = int(os.getenv("SC_MAX_PENDING", "10800"))  # rows kept while the database is down
DOWNSAMPLE_AFTER_DAYS = float(os.getenv("SC_DOWNSAMPLE_AFTER_DAYS", "3650"))
DOWNSAMPLE_INTERVAL = float(os.getenv("SC_DOWNSAMPLE_INTERVAL", "10"))  # seconds per kept row
DOWNSAMPLE_CHECK_INTERVAL = 3600  # seconds between checks for rows to downsample

# Topic published by the PLC -> table of the slow control database
TOPIC_TABLES = {
    MONITOR_PV: ValveState,
    MONITOR_PT: PTReading,
    MONITOR_MFC: MFCReading,
    MONITOR_BPTP: PumpReading,
    MONITOR_TE: TEReading,
    MONITOR_TC: TCReading,
    MONITOR_TCSTS: TCStatus,
}
# Tables saved only when their row changes; they are never downsampled
ON_CHANGE_TABLES = (ValveState, TCStatus)
# Only the analog readings are downsampled; every change of the tables above is kept
DOWNSAMPLED_TABLES = (PTReading, MFCReading, PumpReading, TEReading, TCReading)

# Unphysical value the PLC publishes for a tag when it fails to read it from the device. It is
# saved as is, like any other value; the recorder only logs when a tag starts and stops failing.
IO_ERROR_VALUES = {
    "PT2003Torr": -1,
    "PT2104Torr": -1,
    "MFCFSetSLPM": -1,
    "MFCFMsrSLPM": -1,
    **{f"TP{n}ActSpd": -1 for n in (2001, 2102)},
    **{f"{p}{n}DrvCrt": -1 for p, n in (("BP", 2001), ("BP", 2102), ("TP", 2001), ("TP", 2102))},
    **{f"{p}{n}TmpMtr": -300 for p, n in (("BP", 2001), ("BP", 2102), ("TP", 2001), ("TP", 2102))},
    # Cryocooler: temperatures -300, other reals and the 32-bit error code -1, and the 16-bit
    # unsigned values (V memory in the PLC) 65535
    **{
        name: -300
        for name in (
            "TE2001K",
            "TC2001TmpSetK",
            "TC2001TmpRejC",
            "TC2001TmpMtrC",
            "TC2001TmpCtrlC",
            "TC2001TmpAmbC",
        )
    },
    **{
        name: -1
        for name in (
            "TC2001VltSetV",
            "TC2001VltOutV",
            "TC2001CrtOutA",
            "TC2001VltBusV",
            "TC2001ErrCode",
        )
    },
    **{
        name: 65535
        for name in (
            "TC2001Status",
            "TC2001Mode",
            "TC2001CtrlSts",
            "TC2001MtrSts",
            "TC2001CfgA",
            "TC2001PwrOutW",
        )
    },
}

EPOCH = dt.datetime(1970, 1, 1)
DELETE_BATCH = 1000


def utcnow():
    """Return the current UTC time as a naive datetime, like the other times in the databases."""
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def to_column_value(column, value):
    """Convert a JSON value to the type of the column, or None if it does not fit.

    NaN and infinity, which json.loads accepts, become None too: MySQL rejects them, and one such
    row would make every insert of the queue fail.

    """
    if isinstance(column.type, Boolean):
        return bool(value) if isinstance(value, (bool, int)) else None
    if isinstance(column.type, Integer):
        return int(value) if isinstance(value, (int, float)) and float(value).is_integer() else None
    if isinstance(value, (int, float)) and math.isfinite(value):
        return float(value)
    return None


class SlowControlRecorder:
    """Convert the PLC status messages to rows and insert them into the database in batches."""

    def __init__(self, engine, max_pending=MAX_PENDING):
        self.engine = engine
        # (model, row) not yet saved; when full, the oldest are dropped
        self.pending: deque = deque(maxlen=max_pending)
        self.dropped = 0
        self.lock = threading.Lock()
        # Model -> last queued row of the tables saved only on change
        self.last_rows: dict = {}
        self.warned: set = set()
        # Tag -> time of the first message of its current run of IO errors
        self.io_errors: dict = {}

    def warn_once(self, key, message):
        if key not in self.warned:
            self.warned.add(key)
            print(message)

    def track_io_error(self, name, value, received_at):
        """Log when the PLC starts and stops publishing the IO error value of a tag."""
        error_value = IO_ERROR_VALUES.get(name)
        if error_value is None or value is None:
            return
        since = self.io_errors.get(name)
        if value == error_value and since is None:
            self.io_errors[name] = received_at
            print(f"IO error: the PLC failed to read {name} (published {error_value})")
        elif value != error_value and since is not None:
            del self.io_errors[name]
            print(f"IO error cleared: {name} is read again after {received_at - since}")

    def handle_message(self, topic, payload, received_at):
        """Queue the row of a message, unless its table is saved on change and it did not change."""
        model = TOPIC_TABLES.get(topic)
        if model is None:
            return
        if not isinstance(payload, dict):
            self.warn_once((topic, None), f"Ignoring payload on {topic} that is not a JSON object")
            return

        columns = tag_columns(model)
        for key in payload.keys() - {c.name for c in columns}:
            self.warn_once(
                (topic, key),
                f"Tag {key} on {topic} has no column in {model.__tablename__}, so it is not saved",
            )
        row = {}
        for column in columns:
            raw = payload.get(column.name)
            value = to_column_value(column, raw)
            if column.name not in payload:
                self.warn_once((topic, column.name), f"Tag {column.name} is missing on {topic}")
            elif value is None and raw is not None:
                self.warn_once((topic, column.name), f"Tag {column.name} on {topic} is {raw!r}")
            self.track_io_error(column.name, value, received_at)
            row[column.name] = value

        if model in ON_CHANGE_TABLES:
            if row == self.last_rows.get(model):
                return
            self.last_rows[model] = dict(row)
        row["time"] = received_at

        with self.lock:
            if len(self.pending) == self.pending.maxlen:
                self.dropped += 1
            self.pending.append((model, row))

    def flush(self):
        """Insert the queued rows; on failure keep them to retry at the next flush."""
        with self.lock:
            batch = list(self.pending)
            self.pending.clear()
            dropped, self.dropped = self.dropped, 0
        if dropped:
            print(f"Dropped {dropped} unsaved rows because the queue was full")
        if not batch:
            return

        rows_by_model: dict = {}
        for model, row in batch:
            rows_by_model.setdefault(model, []).append(row)
        try:
            with self.engine.begin() as conn:
                for model, rows in rows_by_model.items():
                    conn.execute(insert(model), rows)
        except SQLAlchemyError as e:
            print(f"Failed to save {len(batch)} rows, will retry: {e}")
            with self.lock:
                # Put the batch back in front of the rows queued meanwhile
                rows = batch + list(self.pending)
                overflow = max(0, len(rows) - self.pending.maxlen)
                self.dropped += overflow
                self.pending.clear()
                self.pending.extend(rows[overflow:])


def floor_to_day(t):
    return t.replace(hour=0, minute=0, second=0, microsecond=0)


def downsample(engine, model, now, after_days=DOWNSAMPLE_AFTER_DAYS, interval=DOWNSAMPLE_INTERVAL):
    """Keep one row per interval (in seconds) of the rows of model older than after_days.

    Rows are thinned one UTC day at a time, up to midnight of the day after_days ago. The progress
    is saved in DownsampleProgress, so each day is thinned only once. Returns the number of deleted
    rows.

    """
    cutoff = floor_to_day(now - dt.timedelta(days=after_days))
    table_name = model.__tablename__
    progress = DownsampleProgress.table_name == table_name
    with engine.connect() as conn:
        start = conn.execute(select(DownsampleProgress.downsampled_until).where(progress)).scalar()
        if start is None:
            start = conn.execute(select(func.min(model.time))).scalar()
            if start is None:
                return 0
            start = floor_to_day(start)

    deleted = 0
    step = dt.timedelta(seconds=interval)
    while start < cutoff:
        end = min(start + dt.timedelta(days=1), cutoff)
        with engine.begin() as conn:
            rows = conn.execute(
                select(model.id, model.time)
                .where(model.time >= start, model.time < end)
                .order_by(model.time, model.id)
            ).all()
            # Keep the first row of each interval
            ids, last_bucket = [], None
            for row_id, row_time in rows:
                bucket = (row_time - EPOCH) // step
                if bucket == last_bucket:
                    ids.append(row_id)
                last_bucket = bucket
            for i in range(0, len(ids), DELETE_BATCH):
                conn.execute(delete(model).where(model.id.in_(ids[i : i + DELETE_BATCH])))

            saved = conn.execute(
                update(DownsampleProgress).where(progress).values(downsampled_until=end)
            )
            if saved.rowcount == 0:
                conn.execute(
                    insert(DownsampleProgress).values(table_name=table_name, downsampled_until=end)
                )
        deleted += len(ids)
        start = end
    return deleted


def connect_database():
    """Create the engine and the tables, waiting until the MySQL server is reachable."""
    while True:
        try:
            return init_slow_control_engine()
        except SQLAlchemyError as e:
            print(f"Slow control database not ready, retrying in 5 s: {e}")
            time.sleep(5)


def main():
    engine = connect_database()
    print("Connected to the slow control database")
    recorder = SlowControlRecorder(engine)

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"Connection to MQTT broker failed: {reason_code}")
            return
        print(f"Connected to MQTT broker at {MQTT_BROKER}:{MQTT_PORT}")
        for topic in TOPIC_TABLES:
            client.subscribe(topic)

    def on_message(client, userdata, msg):
        received_at = utcnow()
        try:
            payload = json.loads(msg.payload.decode())
        except (UnicodeDecodeError, json.JSONDecodeError):
            print(f"Failed to decode JSON from {msg.topic}")
            return
        recorder.handle_message(msg.topic, payload, received_at)

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = on_connect
    client.on_message = on_message
    # Connect in the background thread, which also reconnects if the broker restarts
    client.connect_async(MQTT_BROKER, MQTT_PORT)
    client.loop_start()

    next_downsample = time.monotonic()
    try:
        while True:
            time.sleep(FLUSH_INTERVAL)
            recorder.flush()
            if time.monotonic() >= next_downsample:
                next_downsample = time.monotonic() + DOWNSAMPLE_CHECK_INTERVAL
                for model in DOWNSAMPLED_TABLES:
                    try:
                        deleted = downsample(engine, model, utcnow())
                    except SQLAlchemyError as e:
                        print(f"Failed to downsample {model.__tablename__}: {e}")
                        continue
                    if deleted:
                        print(f"Downsampled {model.__tablename__}: deleted {deleted} rows")
    except KeyboardInterrupt:
        pass
    finally:
        client.loop_stop()
        client.disconnect()
        recorder.flush()


if __name__ == "__main__":
    main()
