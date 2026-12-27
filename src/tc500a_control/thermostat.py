import datetime
from ipaddress import IPv4Interface

from bacpypes3.basetypes import DailySchedule, TimeValue
from bacpypes3.constructeddata import AnyAtomic, ArrayOf
from bacpypes3.ipv4.app import NormalApplication
from bacpypes3.local.device import DeviceObject
from bacpypes3.pdu import Address, IPv4Address
from bacpypes3.primitivedata import Time, Unsigned

from tc500a_control.schema import (
    Days,
    EffTempMode,
    OccupancyState,
    SystemMode,
    Transition,
    WeeklySchedule,
)

OCC_SCHEDULE = "schedule,2"

SCHEDULE_VALUES = {
    OccupancyState.OCCUPIED: 0,
    OccupancyState.UNOCCUPIED: 1,
    OccupancyState.STANDBY: 3,
}

SCHEDULE_STATES = {v: k for k, v in SCHEDULE_VALUES.items()}

SYS_MODE_VALUES = {
    SystemMode.AUTO: 1,
    SystemMode.COOL: 2,
    SystemMode.HEAT: 3,
    SystemMode.EMERGENCY_HEAT: 4,
    SystemMode.OFF: 5,
}
SYS_MODE_NAMES = {v: k for k, v in SYS_MODE_VALUES.items()}

EFF_TEMP_MODE_NAMES = {
    1: EffTempMode.COOL,
    2: EffTempMode.REHEAT,
    3: EffTempMode.HEAT,
    4: EffTempMode.EMERGENCY_HEAT,
    5: EffTempMode.OFF,
}


def _day(changes: list[Transition]) -> DailySchedule:
    """Build one day from transitions.

    Each entry is a change point, not a block: the value holds until the next entry,
    so an occupied workday needs two -- one to switch on, one to switch back.
    """
    return DailySchedule(
        daySchedule=[
            TimeValue(
                time=Time(c.time.isoformat()),
                value=AnyAtomic(Unsigned(SCHEDULE_VALUES[c.state])),
            )
            for c in changes
        ]
    )  # ty: ignore[invalid-explicit-return]


class TC500AThermostat:
    def __init__(self, bacnet: NormalApplication, address: Address):
        self.app = bacnet
        self.address = address

    # Environment
    async def get_temperature(self) -> float:

        temp = await self.app.read_property(
            self.address, "analog-output,18", "present-value"
        )

        return float(temp)

    async def get_humidity(self) -> float:

        value = await self.app.read_property(
            self.address, "analog-output,19", "present-value"
        )

        return float(value)

    # Mode
    async def get_system_mode(self) -> SystemMode:
        value = await self.app.read_property(
            self.address, "multi-state-value,8", "present-value"
        )

        return SYS_MODE_NAMES[int(value)]

    async def set_system_mode(self, mode: SystemMode) -> None:
        await self.app.write_property(
            self.address, "multi-state-value,8", "present-value", SYS_MODE_VALUES[mode]
        )

    async def get_effective_temp_mode(self) -> EffTempMode:
        value = await self.app.read_property(
            self.address, "multi-state-output,6", "present-value"
        )

        return EFF_TEMP_MODE_NAMES[int(value)]

    async def get_active_cool_stages(self) -> int:
        value = await self.app.read_property(
            self.address, "analog-output,11", "present-value"
        )

        return int(value)

    async def get_active_comp_heat_stages(self) -> int:
        value = await self.app.read_property(
            self.address, "analog-output,10", "present-value"
        )

        return int(value)

    # Setpoints
    async def get_effective_cool_setpoint(self) -> float:
        value = await self.app.read_property(
            self.address, "analog-output,4", "present-value"
        )

        return float(value)

    async def get_effective_heat_setpoint(self) -> float:
        value = await self.app.read_property(
            self.address, "analog-output,3", "present-value"
        )

        return float(value)

    async def get_cool_setpoint(self, state: OccupancyState) -> float:
        _COOL_SETPOINTS = {
            OccupancyState.OCCUPIED: "analog-value,4",
            OccupancyState.STANDBY: "analog-value,5",
            OccupancyState.UNOCCUPIED: "analog-value,6",
        }

        objid = _COOL_SETPOINTS.get(state)

        if objid is None:
            raise ValueError("Invalid state")

        value = await self.app.read_property(self.address, objid, "present-value")

        return float(value)

    async def get_heat_setpoint(self, state: OccupancyState) -> float:
        _HEAT_SETPOINTS = {
            OccupancyState.OCCUPIED: "analog-value,7",
            OccupancyState.STANDBY: "analog-value,8",
            OccupancyState.UNOCCUPIED: "analog-value,9",
        }

        objid = _HEAT_SETPOINTS.get(state)

        if objid is None:
            raise ValueError("Invalid state")

        value = await self.app.read_property(self.address, objid, "present-value")

        return float(value)

    async def set_cool_setpoint(self, state: OccupancyState, value: float) -> None:
        _COOL_SETPOINTS = {
            OccupancyState.OCCUPIED: "analog-value,4",
            OccupancyState.STANDBY: "analog-value,5",
            OccupancyState.UNOCCUPIED: "analog-value,6",
        }

        objid = _COOL_SETPOINTS.get(state)

        if objid is None:
            raise ValueError("Invalid state")

        await self.app.write_property(self.address, objid, "present-value", value)

    async def set_heat_setpoint(self, state: OccupancyState, value: float) -> None:
        _HEAT_SETPOINTS = {
            OccupancyState.OCCUPIED: "analog-value,7",
            OccupancyState.STANDBY: "analog-value,8",
            OccupancyState.UNOCCUPIED: "analog-value,9",
        }

        objid = _HEAT_SETPOINTS.get(state)

        if objid is None:
            raise ValueError("Invalid state")

        await self.app.write_property(self.address, objid, "present-value", value)

    # Occupancy
    async def get_occupancy_status(self) -> OccupancyState:
        occ: AnyAtomic = await self.app.read_property(
            self.address, OCC_SCHEDULE, "present-value"
        )

        value = occ.get_value()

        return SCHEDULE_STATES[value]

    async def get_weekly_schedule(self) -> WeeklySchedule:
        """Return each day's transitions, Monday first."""
        week = await self.app.read_property(
            self.address, OCC_SCHEDULE, "weekly-schedule"
        )

        schedule = {}
        for name, entry in zip(Days, week):
            schedule[name] = [
                Transition(
                    time=datetime.time(*tv.time[:2]),
                    state=SCHEDULE_STATES[int(tv.value.get_value())],
                )
                for tv in entry.daySchedule
            ]

        return WeeklySchedule.model_validate(schedule)

    async def set_weekly_schedule(self, week: WeeklySchedule) -> None:
        """Write the weekly program."""
        await self.app.write_property(
            self.address,
            OCC_SCHEDULE,
            "weekly-schedule",
            ArrayOf(DailySchedule)([_day(changes) for _, changes in week]),
        )

    # Usage
    async def get_total_fan_run_time(self) -> float:
        """Read the total time in hours the fan has run."""
        hours = await self.app.read_property(
            self.address, "analog-output,22", "present-value"
        )

        return float(hours)

    async def get_total_compressor_run_time(self) -> float:
        """Read the total time in hours the compressor has run."""
        hours = await self.app.read_property(
            self.address, "analog-output,31", "present-value"
        )

        return float(hours)

    async def get_total_backup_heat_run_time(self) -> float:
        """Read the total time in hours the backup heat has run."""
        hours = await self.app.read_property(
            self.address, "analog-output,27", "present-value"
        )

        return float(hours)


def create_bacnet_client(bind: IPv4Interface) -> NormalApplication:

    device = DeviceObject(
        objectIdentifier=("device", 599),  # must be unique on the network
        objectName="tc500a-control",
    )

    return NormalApplication(device, IPv4Address(str(bind)))
