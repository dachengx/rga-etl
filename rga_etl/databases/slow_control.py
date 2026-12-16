"""SQLAlchemy models of the slow control database.

Each MQTT topic published by the PLC for the monitor has its own table, with one row per stored
message and one column per PLC tag. The columns are named exactly as the keys of the JSON payload,
so a new tag in the PLC needs a new column here. ensure_schema adds it to the existing table; rows
saved before then hold NULL in it.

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
    ErrPTIO = Column(Boolean)  # the PLC failed to read PT2003 or PT2104 in the last cycle
    ErrPTCmd = Column(Boolean)  # the last on/off command to PT2003 or PT2104 failed


class MFCReading(Base):
    """Mass flow controller readings from ``monitor/mfc``."""

    __tablename__ = "mfc_readings"
    id = Column(Integer, primary_key=True)
    time = Column(Timestamp, nullable=False, index=True)

    MFCFSetSLPM = Column(Float)  # setpoint read back from the MFC, SLPM
    MFCFMsrSLPM = Column(Float)  # measurement, SLPM
    ErrMFCIO = Column(Boolean)  # the PLC failed to read the MFC in the last cycle
    ErrMFCCmd = Column(Boolean)  # the last setpoint write to the MFC failed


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
    """Temperature sensor readings from ``monitor/te``.

    TE2002 is the RTD channel of the PLC. Until 2026-12-15 the same channel was published as
    TE2001C; that sensor was on the cold head, so its readings were moved to TE2001K in tc_readings.

    """

    __tablename__ = "te_readings"
    id = Column(Integer, primary_key=True)
    time = Column(Timestamp, nullable=False, index=True)

    TE2002C = Column(Float)  # °C


class TCReading(Base):
    """Cryocooler (Lihan TC4382 with CT5544 controller) readings from ``monitor/tc``.

    TE2001K is the cold head temperature. Rows before the cryocooler was read hold only TE2001K,
    from the PT100 then read by the PLC (published as TE2001C, converted to K).

    """

    __tablename__ = "tc_readings"
    id = Column(Integer, primary_key=True)
    time = Column(Timestamp, nullable=False, index=True)

    TE2001K = Column(Float)  # cold head temperature, K
    TC2001TmpSetK = Column(Float)  # target temperature, K
    TC2001VltSetV = Column(Float)  # set voltage, V
    TC2001VltOutV = Column(Float)  # output voltage, V
    TC2001CrtOutA = Column(Float)  # output current, A
    TC2001PwrOutW = Column(Float)  # output power, W
    TC2001VltBusV = Column(Float)  # bus voltage, V
    TC2001TmpRejC = Column(Float)  # heat rejector temperature, °C
    TC2001TmpMtrC = Column(Float)  # motor temperature, °C
    TC2001TmpCtrlC = Column(Float)  # controller temperature, °C
    TC2001TmpAmbC = Column(Float)  # ambient temperature, °C


class TCStatus(Base):
    """Cryocooler state from ``monitor/tcsts``, stored only when it changes."""

    __tablename__ = "tc_status"
    id = Column(Integer, primary_key=True)
    time = Column(Timestamp, nullable=False, index=True)

    # Status flags: bit 0 running flag, 1 fault flag, 2 control stability flag, 3 power-off flag
    TC2001Status = Column(Integer)
    TC2001Mode = Column(Integer)  # operating mode: 0 power mode, 1 temperature control mode
    TC2001ErrCode = Column(Integer)  # error code, see the error code table of the Modbus manual
    # Controller status: 0 idle, 1 constant power output, 2-4 cooling, 5 heater compensation,
    # 6 heating
    TC2001CtrlSts = Column(Integer)
    TC2001MtrSts = Column(Integer)  # motor status: 0 sliding, 1 idle, 2 start, 3 running
    # Configuration Parameter A (holding register 30), bits from bit 0 temperature control PID
    # enable to bit 7 over-temperature reduction
    TC2001CfgA = Column(Integer)
    ErrTC2001IO = Column(Boolean)  # the PLC failed to read the controller in the last cycle
    ErrTC2001Cmd = Column(Boolean)  # the last command to the controller failed


class DownsampleProgress(Base):
    """How far each table has been downsampled, so that old rows are thinned only once."""

    __tablename__ = "downsample_progress"
    table_name = Column(String(64), primary_key=True)
    downsampled_until = Column(Timestamp, nullable=False)


def tag_columns(model):
    """Return the columns of a reading table that hold PLC tags."""
    return [c for c in model.__table__.columns if c.name not in ("id", "time")]


def ensure_schema(engine):
    """Create the missing tables and add the missing columns to the existing ones.

    Only columns are added: a column removed or changed in the model is left as it is in the
    database.

    """
    Base.metadata.create_all(engine)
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
