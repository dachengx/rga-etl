"""SQLAlchemy models of the slow control database.

Each MQTT topic published by the PLC for the monitor has its own table, with one row per stored
message and one column per PLC tag. The columns are named exactly as the keys of the JSON payload,
so a new tag in the PLC needs a new column here (and an ALTER TABLE on an existing database).

All times are in UTC, taken when the recorder received the message, because the payloads carry no
timestamp.

"""

from sqlalchemy import Column, Boolean, Integer, String, Float, DateTime
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import DeclarativeBase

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

    PT2001Tor = Column(Float)  # Torr
    PT2002Bar = Column(Float)  # bar
    PT2003Tor = Column(Float)  # Torr
    PT2104Tor = Column(Float)  # Torr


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


class DownsampleProgress(Base):
    """How far each table has been downsampled, so that old rows are thinned only once."""

    __tablename__ = "downsample_progress"
    table_name = Column(String(64), primary_key=True)
    downsampled_until = Column(Timestamp, nullable=False)


def tag_columns(model):
    """Return the columns of a reading table that hold PLC tags."""
    return [c for c in model.__table__.columns if c.name not in ("id", "time")]


def ensure_schema(engine):
    """Ensure that the database schema is created."""
    Base.metadata.create_all(engine)
