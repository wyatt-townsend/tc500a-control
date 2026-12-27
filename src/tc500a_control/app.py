import datetime
import logging
from contextlib import asynccontextmanager
from typing import Annotated

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from bacpypes3.pdu import Address
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from sqlmodel.ext.asyncio.session import AsyncSession

from tc500a_control.db import engine, get_session, init_db
from tc500a_control.history import get_usage_history
from tc500a_control.schema import (
    HealthStatus,
    HumidityValue,
    OccupancyState,
    OccupancyValue,
    SetpointValue,
    SystemModeValue,
    TemperatureValue,
    ThermostatList,
    UsageHistory,
    UsageValue,
    WeeklySchedule,
)
from tc500a_control.settings import get_settings
from tc500a_control.thermostat import TC500AThermostat, create_bacnet_client
from tc500a_control.usage import poll_once, read_usage_value

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()

    if not settings.thermostats:
        raise RuntimeError("No thermostats configured; see thermostats.example.toml")

    await init_db()

    bacnet = create_bacnet_client(settings.bacnet_bind_interface)

    app.state.thermostats = {
        thermostat_id: TC500AThermostat(bacnet, Address(str(config.address)))
        for thermostat_id, config in settings.thermostats.items()
    }

    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        poll_once,
        "interval",
        seconds=settings.poll_interval_seconds,
        args=[app.state.thermostats],
        next_run_time=datetime.datetime.now(datetime.UTC),
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()

    logger.info(
        "Polling %d thermostats (%s) every %ds",
        len(app.state.thermostats),
        ", ".join(app.state.thermostats),
        settings.poll_interval_seconds,
    )

    try:
        yield
    finally:
        logger.info("Shutting down")
        scheduler.shutdown(wait=False)
        await engine.dispose()
        bacnet.close()


def get_thermostat(request: Request, thermostat_id: str) -> TC500AThermostat:
    thermostat = request.app.state.thermostats.get(thermostat_id)

    if thermostat is None:
        raise HTTPException(
            status_code=404, detail=f"Unknown thermostat: {thermostat_id}"
        )

    return thermostat


ThermostatDep = Annotated[TC500AThermostat, Depends(get_thermostat)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]

app = FastAPI(title="TC500A Control", lifespan=lifespan)
api = APIRouter(prefix="/api")
device = APIRouter(prefix="/thermostats/{thermostat_id}")

# Frontend
app.include_router(api)
app.frontend("/", directory="frontend/dist", check_dir=False)


# API
@app.get("/health")
def health() -> HealthStatus:
    return HealthStatus(status="ok")


@api.get("/thermostats")
async def list_thermostats(request: Request) -> ThermostatList:
    return ThermostatList(thermostats=list(request.app.state.thermostats))


@api.get("/usage/history")
async def read_usage_history(
    request: Request,
    session: SessionDep,
    days: Annotated[int, Query(ge=1, le=366)] = 7,
) -> UsageHistory:
    thermostat_ids = list(request.app.state.thermostats)
    return await get_usage_history(session, thermostat_ids, days)


# Environment
@device.get("/temperature")
async def read_temp(thermostat: ThermostatDep) -> TemperatureValue:
    current = await thermostat.get_temperature()

    return TemperatureValue(temperature=current)


@device.get("/humidity")
async def read_humidity(thermostat: ThermostatDep) -> HumidityValue:
    current = await thermostat.get_humidity()

    return HumidityValue(humidity=current)


# Mode
@device.get("/mode")
async def read_system_mode(thermostat: ThermostatDep) -> SystemModeValue:
    current = await thermostat.get_system_mode()

    return SystemModeValue(mode=current)


@device.put("/mode")
async def write_system_mode(
    thermostat: ThermostatDep, target: SystemModeValue
) -> SystemModeValue:
    await thermostat.set_system_mode(target.mode)
    current = await thermostat.get_system_mode()

    return SystemModeValue(mode=current)


# Setpoints
setpoints = APIRouter(prefix="/setpoints")


@setpoints.get("/cool/effective")
async def read_effective_cool_setpoint(thermostat: ThermostatDep) -> SetpointValue:
    current = await thermostat.get_effective_cool_setpoint()

    return SetpointValue(setpoint=current)


@setpoints.get("/heat/effective")
async def read_effective_heat_setpoint(thermostat: ThermostatDep) -> SetpointValue:
    current = await thermostat.get_effective_heat_setpoint()

    return SetpointValue(setpoint=current)


@setpoints.get("/cool/{state}")
async def read_cool_setpoint(
    thermostat: ThermostatDep, state: OccupancyState
) -> SetpointValue:
    current = await thermostat.get_cool_setpoint(state)

    return SetpointValue(setpoint=current)


@setpoints.get("/heat/{state}")
async def read_heat_setpoint(
    thermostat: ThermostatDep, state: OccupancyState
) -> SetpointValue:
    current = await thermostat.get_heat_setpoint(state)

    return SetpointValue(setpoint=current)


@setpoints.put("/cool/{state}")
async def write_cool_setpoint(
    thermostat: ThermostatDep, state: OccupancyState, target: SetpointValue
) -> SetpointValue:
    await thermostat.set_cool_setpoint(state, target.setpoint)

    current = await thermostat.get_cool_setpoint(state)

    return SetpointValue(setpoint=current)


@setpoints.put("/heat/{state}")
async def write_heat_setpoint(
    thermostat: ThermostatDep, state: OccupancyState, target: SetpointValue
) -> SetpointValue:
    await thermostat.set_heat_setpoint(state, target.setpoint)

    current = await thermostat.get_heat_setpoint(state)

    return SetpointValue(setpoint=current)


# Occupancy
@device.get("/occupancy")
async def read_occupancy(thermostat: ThermostatDep) -> OccupancyValue:
    current = await thermostat.get_occupancy_status()

    return OccupancyValue(occupancy=current)


@device.get("/schedule")
async def read_schedule(thermostat: ThermostatDep) -> WeeklySchedule:
    return await thermostat.get_weekly_schedule()


@device.put("/schedule")
async def write_schedule(
    thermostat: ThermostatDep, schedule: WeeklySchedule
) -> WeeklySchedule:
    await thermostat.set_weekly_schedule(schedule)

    return await thermostat.get_weekly_schedule()


# Usage
@device.get("/usage")
async def read_usage(thermostat: ThermostatDep) -> UsageValue:
    return await read_usage_value(thermostat)


device.include_router(setpoints)
api.include_router(device)
app.include_router(api)
