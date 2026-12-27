import datetime
from collections.abc import AsyncGenerator

from sqlalchemy import Index, event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel import Field, SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from tc500a_control.settings import get_settings


class UsageSnapshot(SQLModel, table=True):
    __tablename__ = "usage_snapshot"
    __table_args__ = (
        Index("ix_usage_snapshot_thermostat_time", "thermostat_id", "ts"),
    )

    id: int | None = Field(default=None, primary_key=True)
    thermostat_id: str
    ts: datetime.datetime
    fan_hours: float
    compressor_hours: float
    backup_heat_hours: float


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
