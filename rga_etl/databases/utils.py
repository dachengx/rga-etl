import os
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from rga_etl.databases import rga, slow_control


def mysql_url(database):
    """Build the MySQL connection URL of a database from environment variables."""
    load_dotenv()
    host = os.getenv("MYSQL_HOST", "127.0.0.1")
    port = os.getenv("MYSQL_PORT", "3306")
    user = os.getenv("MYSQL_USER", "rga_user")
    pw = os.getenv("MYSQL_PASSWORD", "rgapw")
    return f"mysql+mysqlconnector://{user}:{pw}@{host}:{port}/{database}"


def init_engine(database):
    """Initialize the SQLAlchemy engine of a database on the MySQL server."""
    return create_engine(mysql_url(database), pool_pre_ping=True, pool_recycle=3600)


def init_rga_session():
    """Initialize the SQLAlchemy session of the RGA database."""
    load_dotenv()
    engine = init_engine(os.getenv("MYSQL_RGA_DB", "rga"))
    rga.ensure_schema(engine)
    # set expire_on_commit to False to prevent attributes from being expired
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    return Session


def init_slow_control_engine():
    """Initialize the SQLAlchemy engine of the slow control database."""
    load_dotenv()
    engine = init_engine(os.getenv("MYSQL_SC_DB", "slow_control"))
    slow_control.ensure_schema(engine)
    return engine


def init_instrument(session):
    """Initialize the Instrument in the database if it doesn't exist."""
    load_dotenv()
    name = os.getenv("RGA_MODEL", "RGA200")
    instrument = session.query(rga.Instrument).filter_by(name=name).one_or_none()
    if not instrument:
        serial = os.getenv("RGA_SERIAL_NUMBER", "17405")
        instrument = rga.Instrument(name=name, serial=serial)
        session.add(instrument)
        session.commit()
    return instrument
