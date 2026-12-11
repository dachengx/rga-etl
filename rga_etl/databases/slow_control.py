"""SQLAlchemy models of the slow control database.

Each MQTT topic published by the PLC for the monitor has its own table, with one row per stored
message and one column per PLC tag. The columns are named exactly as the keys of the JSON payload,
so a new tag in the PLC needs a new column here. ensure_schema adds it to the existing table; rows
saved before then hold NULL in it. A column renamed in the PLC is renamed in the existing table by
ensure_schema too, if it is listed in RENAMED_COLUMNS.

All times are in UTC, taken when the recorder received the message, because the payloads carry no
timestamp.

"""

from sqlalchemy import Column, Boolean, Integer, String, Float, DateTime, inspect, text
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.schema import CreateColumn

# Millisecond precision in MySQL, plain DATETIME in other databases
Timestamp = DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql")


class Base(DeclarativeBase):
    pass


class ValveState(Base):
    """Valve states from ``monitor/pv``, stored only when any valve changes; True means open."""

    __tablename__ = "valve_states"
    id = Column(Integer, primary_key=True)
    time = Column(Timestamp, nullable=False, index=True)

    PV2001 = Column(Boolean)
    PV2002 = Column(Boolean)
    PV2003 = Column(Boolean)
    PV2004 = Column(Boolean)
    PV2005 = Column(Boolean)
    PV2006 = Column(Boolean)
    PV2009 = Column(Boolean)
    PV2010 = Column(Boolean)
    PV2011 = Column(Boolean)
    PV2112 = Column(Boolean)
    PV2113 = Column(Boolean)
    PV2114 = Column(Boolean)
    PV2115 = Column(Boolean)
    PV2116 = Column(Boolean)


class PTReading(Base):
    """Pressure readings from ``monitor/pt``."""

    __tablename__ = "pt_readings"
    id = Column(Integer, primary_key=True)
    time = Column(Timestamp, nullable=False, index=True)

    PT2001Torr = Column(Float)  # Torr
    PT2002bar = Column(Float)  # bar
    PT2003Torr = Column(Float)  # Torr
    PT2104Torr = Column(Float)  # Torr
    PT2105bar = Column(Float)  # bar


class MFCReading(Base):
    """Mass flow controller readings from ``monitor/mfc``."""

    __tablename__ = "mfc_readings"
    id = Column(Integer, primary_key=True)
    time = Column(Timestamp, nullable=False, index=True)

    MFCFSetSLPM = Column(Float)  # setpoint, SLPM
    MFCFMsrSLPM = Column(Float)  # measurement, SLPM


class PumpReading(Base):
    """Booster (BP) and turbo (TP) pump readings from ``monitor/bptp``."""

    __tablename__ = "pump_readings"
    id = Column(Integer, primary_key=True)
    time = Column(Timestamp, nullable=False, index=True)

    BP2001DrvCrt = Column(Float)  # drive current, A
    BP2001TmpMtr = Column(Float)  # motor temperature, whole °C
    BP2102DrvCrt = Column(Float)
    BP2102TmpMtr = Column(Float)
    TP2001ActSpd = Column(Float)  # actual rotation speed, Hz
    TP2001DrvCrt = Column(Float)
    TP2001TmpMtr = Column(Float)
    TP2102ActSpd = Column(Float)
    TP2102DrvCrt = Column(Float)
    TP2102TmpMtr = Column(Float)


class TEReading(Base):
    """Temperature sensor readings from ``monitor/te``."""

    __tablename__ = "te_readings"
    id = Column(Integer, primary_key=True)
    time = Column(Timestamp, nullable=False, index=True)

    TE2001C = Column(Float)  # °C


class DownsampleProgress(Base):
    """How far each table has been downsampled, so that old rows are thinned only once."""

    __tablename__ = "downsample_progress"
    table_name = Column(String(64), primary_key=True)
    downsampled_until = Column(Timestamp, nullable=False)


# Table -> old column name -> new column name. The pressures were first published as PT2001Tor,
# PT2002Bar etc.; the values and their units are unchanged.
RENAMED_COLUMNS = {
    "pt_readings": {
        "PT2001Tor": "PT2001Torr",
        "PT2002Bar": "PT2002bar",
        "PT2003Tor": "PT2003Torr",
        "PT2104Tor": "PT2104Torr",
        "PT2105Bar": "PT2105bar",
    },
}


def tag_columns(model):
    """Return the columns of a reading table that hold PLC tags."""
    return [c for c in model.__table__.columns if c.name not in ("id", "time")]


def rename_columns(engine):
    """Rename the columns of RENAMED_COLUMNS that still have their old name."""
    preparer = engine.dialect.identifier_preparer
    with engine.begin() as conn:
        inspector = inspect(conn)
        for table_name, renames in RENAMED_COLUMNS.items():
            existing = {c["name"] for c in inspector.get_columns(table_name)}
            for old, new in renames.items():
                if old not in existing:
                    continue
                if new in existing:
                    print(f"Not renaming {old} of {table_name}: {new} exists too")
                    continue
                conn.execute(
                    text(
                        f"ALTER TABLE {preparer.quote(table_name)} "
                        f"RENAME COLUMN {preparer.quote(old)} TO {preparer.quote(new)}"
                    )
                )
                print(f"Renamed column {old} of {table_name} to {new}")


def ensure_schema(engine):
    """Create the missing tables, rename the columns of RENAMED_COLUMNS, and add missing columns.

    Only columns are added or renamed: a column removed or changed otherwise is left as it is in
    the database.

    """
    Base.metadata.create_all(engine)
    rename_columns(engine)
    preparer = engine.dialect.identifier_preparer
    with engine.begin() as conn:
        inspector = inspect(conn)
        for table in Base.metadata.sorted_tables:
            existing = {c["name"] for c in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in existing:
                    continue
                ddl = CreateColumn(column).compile(dialect=engine.dialect)
                conn.execute(text(f"ALTER TABLE {preparer.format_table(table)} ADD COLUMN {ddl}"))
                print(f"Added column {column.name} to {table.name}")
