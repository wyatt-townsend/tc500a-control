import asyncio
import datetime
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from tc500a_control.db import Sample, SessionLocal
from tc500a_control.schema import UsageValue
from tc500a_control.settings import get_settings
from tc500a_control.thermostat import TC500AThermostat

logger = logging.getLogger(__name__)

# Leave room inside one poll interval for the database write.
SAMPLE_BUDGET_FRACTION = 0.8


async def read_usage_value(thermostat: TC500AThermostat) -> UsageValue:
    fan_hours = await thermostat.get_total_fan_run_time()
    compressor_hours = await thermostat.get_total_compressor_run_time()
    backup_heat_hours = await thermostat.get_total_backup_heat_run_time()
    return UsageValue(
        fan_hours=fan_hours,
        compressor_hours=compressor_hours,
        backup_heat_hours=backup_heat_hours,
    )


async def read_sample(
    thermostat: TC500AThermostat, timeout_seconds: float
) -> dict[str, Any]:
    """Read every sampled point. A failed read becomes None and is named in ``error``."""
    sample: dict[str, Any] = {}
    failed: list[str] = []

    reads: dict[str, Callable[[], Awaitable[Any]]] = {
        "fan_hours": thermostat.get_total_fan_run_time,
        "compressor_hours": thermostat.get_total_compressor_run_time,
        "backup_heat_hours": thermostat.get_total_backup_heat_run_time,
        "space_temp": thermostat.get_temperature,
        "humidity": thermostat.get_humidity,
        "heat_setpoint": thermostat.get_effective_heat_setpoint,
        "cool_setpoint": thermostat.get_effective_cool_setpoint,
        "mode": thermostat.get_system_mode,
        "eff_temp_mode": thermostat.get_effective_temp_mode,
        "cool_stages": thermostat.get_active_cool_stages,
        "comp_heat_stages": thermostat.get_active_comp_heat_stages,
    }

    def mark_failed(name: str) -> None:
        sample[name] = None
        if name not in failed:
            failed.append(name)

    try:
        async with asyncio.timeout(timeout_seconds):
            for name, read in reads.items():
                try:
                    sample[name] = await read()
                except Exception:
                    logger.debug(
                        "Read %s failed for %s",
                        name,
                        thermostat.address,
                        exc_info=True,
                    )
                    mark_failed(name)
    except TimeoutError:
        for name in reads:
            if name not in sample:
                mark_failed(name)

    cool_stages = sample.get("cool_stages")
    comp_heat_stages = sample.get("comp_heat_stages")
    compressor_stages = (
        cool_stages + comp_heat_stages
        if cool_stages is not None and comp_heat_stages is not None
        else None
    )

    mode = sample.get("mode")
    eff_temp_mode = sample.get("eff_temp_mode")

    return {
        "fan_hours": sample.get("fan_hours"),
        "compressor_hours": sample.get("compressor_hours"),
        "backup_heat_hours": sample.get("backup_heat_hours"),
        "space_temp": sample.get("space_temp"),
        "heat_setpoint": sample.get("heat_setpoint"),
        "cool_setpoint": sample.get("cool_setpoint"),
        "humidity": sample.get("humidity"),
        "compressor_stages": compressor_stages,
        "eff_temp_mode": eff_temp_mode.value if eff_temp_mode is not None else None,
        "mode": mode.value if mode is not None else None,
        "error": ", ".join(failed) or None,
    }


async def poll_once(thermostats: dict[str, TC500AThermostat]) -> None:
    timeout = get_settings().poll_interval_seconds * SAMPLE_BUDGET_FRACTION
    ts = datetime.datetime.now(datetime.UTC)

    results = await asyncio.gather(
        *(read_sample(thermostat, timeout) for thermostat in thermostats.values()),
        return_exceptions=True,
    )

    rows: list[Sample] = []
    for thermostat_id, result in zip(thermostats, results):
        if isinstance(result, BaseException):
            logger.error("Sample failed for %s: %s", thermostat_id, result)
            result = {"error": type(result).__name__}
        elif result["error"]:
            logger.warning("Partial sample for %s: %s", thermostat_id, result["error"])

        rows.append(Sample(thermostat_id=thermostat_id, ts=ts, **result))

    async with SessionLocal() as session:
        for row in rows:
            session.add(row)
        await session.commit()
