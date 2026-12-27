import datetime
import itertools
from collections.abc import Sequence
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from tc500a_control.db import Sample
from tc500a_control.schema import (
    ThermostatUsage,
    UsageChange,
    UsageDay,
    UsageHistory,
    UsageLifetime,
    UsageTotals,
)
from tc500a_control.settings import get_settings

COOL_MODES = {"cool", "reheat"}
HEAT_MODES = {"heat", "emergency-heat"}
CHANGE_FIELDS = ("mode", "heat_setpoint", "cool_setpoint")


def local_midnight(day: datetime.date, tz: ZoneInfo) -> datetime.datetime:
    """Start of ``day`` in local time, as a UTC datetime."""
    return datetime.datetime.combine(day, datetime.time.min, tzinfo=tz).astimezone(
        datetime.UTC
    )


@dataclass
class _Acc:
    compressor_hours: float = 0.0
    heating_hours: float = 0.0
    cooling_hours: float = 0.0
    fan_hours: float = 0.0
    backup_heat_hours: float = 0.0
    covered_seconds: float = 0.0
    complete_samples: int = 0
    expected_samples: float = 0.0
    starts: int = 0
    run_minutes: list[float] = field(default_factory=list)
    space_temp_sum: float = 0.0
    space_temp_count: int = 0
    heat_setpoint_sum: float = 0.0
    heat_setpoint_count: int = 0
    cool_setpoint_sum: float = 0.0
    cool_setpoint_count: int = 0
    humidity_sum: float = 0.0
    humidity_count: int = 0

    def add_comfort(self, sample: Sample) -> None:
        if sample.space_temp is not None:
            self.space_temp_sum += sample.space_temp
            self.space_temp_count += 1
        if sample.heat_setpoint is not None:
            self.heat_setpoint_sum += sample.heat_setpoint
            self.heat_setpoint_count += 1
        if sample.cool_setpoint is not None:
            self.cool_setpoint_sum += sample.cool_setpoint
            self.cool_setpoint_count += 1
        if sample.humidity is not None:
            self.humidity_sum += sample.humidity
            self.humidity_count += 1

    def add_deltas(self, previous: Sample, current: Sample, dt: float) -> None:
        if previous.fan_hours is not None and current.fan_hours is not None:
            delta = current.fan_hours - previous.fan_hours
            if delta >= 0:
                self.fan_hours += delta

        if (
            previous.backup_heat_hours is not None
            and current.backup_heat_hours is not None
        ):
            delta = current.backup_heat_hours - previous.backup_heat_hours
            if delta >= 0:
                self.backup_heat_hours += delta

        if (
            previous.compressor_hours is not None
            and current.compressor_hours is not None
        ):
            delta = current.compressor_hours - previous.compressor_hours
            if delta >= 0:
                self.compressor_hours += delta
                self.covered_seconds += dt
                if current.eff_temp_mode in COOL_MODES:
                    self.cooling_hours += delta
                elif current.eff_temp_mode in HEAT_MODES:
                    self.heating_hours += delta

    @property
    def covered_hours(self) -> float:
        return self.covered_seconds / 3600

    @property
    def duty_cycle(self) -> float | None:
        if self.covered_seconds <= 0:
            return None
        return self.compressor_hours / self.covered_hours

    @property
    def avg_run_minutes(self) -> float | None:
        if not self.run_minutes:
            return None
        return sum(self.run_minutes) / len(self.run_minutes)

    @property
    def coverage(self) -> float:
        if self.expected_samples <= 0:
            return 0.0
        return min(1.0, self.complete_samples / self.expected_samples)

    def averages(self) -> tuple[float | None, float | None, float | None, float | None]:
        space_temp = (
            self.space_temp_sum / self.space_temp_count
            if self.space_temp_count
            else None
        )
        heat_setpoint = (
            self.heat_setpoint_sum / self.heat_setpoint_count
            if self.heat_setpoint_count
            else None
        )
        cool_setpoint = (
            self.cool_setpoint_sum / self.cool_setpoint_count
            if self.cool_setpoint_count
            else None
        )
        humidity = (
            self.humidity_sum / self.humidity_count if self.humidity_count else None
        )
        return space_temp, heat_setpoint, cool_setpoint, humidity


def _changes_between(previous: Sample, current: Sample) -> list[UsageChange]:
    changes: list[UsageChange] = []

    if (
        previous.mode is not None
        and current.mode is not None
        and previous.mode != current.mode
    ):
        changes.append(
            UsageChange(
                ts=current.ts, field="mode", before=previous.mode, after=current.mode
            )
        )

    for name in ("heat_setpoint", "cool_setpoint"):
        before = getattr(previous, name)
        after = getattr(current, name)
        if before is None or after is None:
            continue
        if abs(before - after) >= 0.05:
            changes.append(
                UsageChange(
                    ts=current.ts,
                    field=name,
                    before=f"{before:g}",
                    after=f"{after:g}",
                )
            )

    return changes


def _aggregate_thermostat(
    thermostat_id: str,
    rows: Sequence[Sample],
    day_list: list[datetime.date],
    tz: ZoneInfo,
    interval: float,
    start: datetime.datetime,
    now: datetime.datetime,
    max_gap: float,
    lifetime: UsageLifetime,
) -> ThermostatUsage:
    day_accs = {day: _Acc() for day in day_list}
    total = _Acc()
    changes: list[UsageChange] = []

    for sample in rows:
        if sample.ts < start or sample.ts > now:
            continue
        acc = day_accs.get(sample.ts.astimezone(tz).date())
        if acc is None:
            continue
        for target in (acc, total):
            if sample.error is None:
                target.complete_samples += 1
            target.add_comfort(sample)

    # Number of samples in the currently open compressor run.
    run_on_samples = 0
    run_day: datetime.date | None = None

    for previous, current in itertools.pairwise(rows):
        if current.ts < start or current.ts > now:
            continue

        dt = (current.ts - previous.ts).total_seconds()
        if dt <= 0 or dt > max_gap:
            run_on_samples = 0
            run_day = None
            continue

        current_day = current.ts.astimezone(tz).date()
        acc = day_accs.get(current_day)
        if acc is None:
            continue

        for target in (acc, total):
            target.add_deltas(previous, current, dt)

        changes.extend(_changes_between(previous, current))

        if previous.compressor_stages is None or current.compressor_stages is None:
            run_on_samples = 0
            run_day = None
            continue

        was_on = previous.compressor_stages > 0
        is_on = current.compressor_stages > 0

        if not was_on and is_on:
            run_on_samples = 1
            run_day = current_day
            acc.starts += 1
            total.starts += 1
        elif was_on and is_on:
            if run_on_samples > 0:
                run_on_samples += 1
        elif was_on and not is_on:
            if run_on_samples > 0:
                minutes = run_on_samples * interval / 60
                run_acc = day_accs.get(run_day) if run_day is not None else None
                if run_acc is not None:
                    run_acc.run_minutes.append(minutes)
                total.run_minutes.append(minutes)
            run_on_samples = 0
            run_day = None

    for day, acc in day_accs.items():
        day_start = local_midnight(day, tz)
        day_end = local_midnight(day + datetime.timedelta(days=1), tz)
        elapsed = max(0.0, (min(day_end, now) - max(day_start, start)).total_seconds())
        acc.expected_samples = elapsed / interval
    total.expected_samples = max(0.0, (now - start).total_seconds()) / interval

    days = []
    for day in day_list:
        acc = day_accs[day]
        space_temp, heat_setpoint, cool_setpoint, humidity = acc.averages()
        days.append(
            UsageDay(
                date=day,
                compressor_hours=acc.compressor_hours,
                heating_hours=acc.heating_hours,
                cooling_hours=acc.cooling_hours,
                fan_hours=acc.fan_hours,
                backup_heat_hours=acc.backup_heat_hours,
                covered_hours=acc.covered_hours,
                duty_cycle=acc.duty_cycle,
                starts=acc.starts,
                avg_run_minutes=acc.avg_run_minutes,
                space_temp=space_temp,
                heat_setpoint=heat_setpoint,
                cool_setpoint=cool_setpoint,
                humidity=humidity,
                coverage=acc.coverage,
            )
        )

    totals = UsageTotals(
        compressor_hours=total.compressor_hours,
        heating_hours=total.heating_hours,
        cooling_hours=total.cooling_hours,
        fan_hours=total.fan_hours,
        backup_heat_hours=total.backup_heat_hours,
        covered_hours=total.covered_hours,
        duty_cycle=total.duty_cycle,
        starts=total.starts,
        avg_run_minutes=total.avg_run_minutes,
        coverage=total.coverage,
    )

    return ThermostatUsage(
        thermostat_id=thermostat_id,
        days=days,
        changes=changes,
        totals=totals,
        lifetime=lifetime,
    )


async def _lifetime(
    session: AsyncSession, thermostat_id: str, now: datetime.datetime
) -> UsageLifetime:
    """Newest value of each counter, and the change since it was first seen."""
    fields = ("fan_hours", "compressor_hours", "backup_heat_hours")

    async def edge_sample(field: str, newest: bool) -> Sample | None:
        column = getattr(Sample, field)
        ordering = Sample.ts.desc() if newest else Sample.ts.asc()
        return (
            await session.exec(
                select(Sample)
                .where(
                    Sample.thermostat_id == thermostat_id,
                    Sample.ts <= now,
                    column.is_not(None),
                )
                .order_by(ordering)
                .limit(1)
            )
        ).first()

    newest_rows = {field: await edge_sample(field, newest=True) for field in fields}
    oldest_rows = {field: await edge_sample(field, newest=False) for field in fields}

    newest_times = [row.ts for row in newest_rows.values() if row is not None]
    oldest_times = [row.ts for row in oldest_rows.values() if row is not None]

    def current(field: str) -> float | None:
        row = newest_rows[field]
        return getattr(row, field) if row is not None else None

    def tracked(field: str) -> float | None:
        old = oldest_rows[field]
        new = newest_rows[field]
        if old is None or new is None:
            return None
        start = getattr(old, field)
        end = getattr(new, field)
        if start is None or end is None or end < start:
            return None
        return end - start

    return UsageLifetime(
        ts=max(newest_times) if newest_times else None,
        fan_hours=current("fan_hours"),
        compressor_hours=current("compressor_hours"),
        backup_heat_hours=current("backup_heat_hours"),
        tracked_since=min(oldest_times) if oldest_times else None,
        fan_hours_tracked=tracked("fan_hours"),
        compressor_hours_tracked=tracked("compressor_hours"),
        backup_heat_hours_tracked=tracked("backup_heat_hours"),
    )


async def get_usage_history(
    session: AsyncSession, thermostat_ids: list[str], days: int
) -> UsageHistory:
    settings = get_settings()
    tz = ZoneInfo(settings.timezone)
    interval = float(settings.poll_interval_seconds)
    max_gap = interval * 2

    now = datetime.datetime.now(datetime.UTC)
    today = now.astimezone(tz).date()
    first_day = today - datetime.timedelta(days=days - 1)
    start = local_midnight(first_day, tz)
    day_list = [first_day + datetime.timedelta(days=offset) for offset in range(days)]

    # One extra sample before the range lets the first interval keep its delta.
    fetch_from = start - datetime.timedelta(seconds=max_gap)

    thermostats = []
    for thermostat_id in thermostat_ids:
        rows = (
            await session.exec(
                select(Sample)
                .where(
                    Sample.thermostat_id == thermostat_id,
                    Sample.ts >= fetch_from,
                    Sample.ts <= now,
                )
                .order_by(Sample.ts)
            )
        ).all()
        thermostats.append(
            _aggregate_thermostat(
                thermostat_id,
                rows,
                day_list,
                tz,
                interval,
                start,
                now,
                max_gap,
                await _lifetime(session, thermostat_id, now),
            )
        )

    return UsageHistory(days=days, start=start, end=now, thermostats=thermostats)
