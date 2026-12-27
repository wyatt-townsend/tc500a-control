import datetime
from collections.abc import AsyncGenerator

from sqlalchemy import Index, event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel import Field, SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from tc500a_control.settings import get_settings


class Sample(SQLModel, table=True):
    """One poll result for one thermostat.

    Metric columns are null when that read failed. ``error`` is null when every
    read succeeded, which marks the row as a complete sample for coverage.
    """

    __tablename__ = "sample"
    __table_args__ = (Index("ix_sample_thermostat_time", "thermostat_id", "ts"),)

    id: int | None = Field(default=None, primary_key=True)
    thermostat_id: str
    ts: datetime.datetime
    fan_hours: float | None = None
    compressor_hours: float | None = None
    backup_heat_hours: float | None = None
    space_temp: float | None = None
    heat_setpoint: float | None = None
    cool_setpoint: float | None = None
    humidity: float | None = None
    compressor_stages: int | None = None
    eff_temp_mode: str | None = None
    mode: str | None = None
    error: str | None = None


engine = create_async_engine(get_settings().database_url)
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@event.listens_for(engine.sync_engine, "connect")
def _set_sqlite_pragmas(dbapi_connection, connection_record) -> None:
    """WAL lets readers and the writer work at the same time."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)


async def get_session() -> AsyncGenerator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
