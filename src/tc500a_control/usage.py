import datetime
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from tc500a_control.db import SessionLocal, UsageSnapshot
from tc500a_control.schema import UsageValue
from tc500a_control.thermostat import TC500AThermostat

logger = logging.getLogger(__name__)


async def read_usage_value(thermostat: TC500AThermostat) -> UsageValue:
    fan_hours = await thermostat.get_total_fan_run_time()
    compressor_hours = await thermostat.get_total_compressor_run_time()
    backup_heat_hours = await thermostat.get_total_backup_heat_run_time()
    return UsageValue(
        fan_hours=fan_hours,
        compressor_hours=compressor_hours,
        backup_heat_hours=backup_heat_hours,
    )


async def save_usage_value(
    session: AsyncSession, thermostat_id: str, value: UsageValue
) -> None:
    session.add(
        UsageSnapshot(
            thermostat_id=thermostat_id,
            ts=datetime.datetime.now(datetime.UTC),
            fan_hours=value.fan_hours,
            compressor_hours=value.compressor_hours,
            backup_heat_hours=value.backup_heat_hours,
        )
    )


async def poll_once(thermostats: dict[str, TC500AThermostat]) -> None:
    async with SessionLocal() as session:
        for thermostat_id, thermostat in thermostats.items():
            try:
                usage = await read_usage_value(thermostat)
            except Exception:
                logger.exception("Usage poll failed for %s", thermostat_id)
                continue

            await save_usage_value(session, thermostat_id, usage)

        await session.commit()
