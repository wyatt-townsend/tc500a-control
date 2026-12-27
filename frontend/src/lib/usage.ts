import type { UsageChange, UsageDay } from '@/api/client'
import { formatTemp } from '@/lib/display'

// One fixed color per thermostat, in configured order.
export const thermostatPalette = [
  '#5b9cf6',
  '#f0a04b',
  '#b58cf2',
  '#53c08a',
  '#ef7fa8',
]

export function thermostatColor(ids: string[], id: string) {
  const index = ids.indexOf(id)
  return thermostatPalette[index % thermostatPalette.length]
}

export const runtimeMetrics = [
  { key: 'compressor_hours', label: 'Heating & cooling' },
  { key: 'heating_hours', label: 'Heating' },
  { key: 'cooling_hours', label: 'Cooling' },
  { key: 'fan_hours', label: 'Fan' },
  { key: 'backup_heat_hours', label: 'Backup heat' },
] as const

export type RuntimeMetricKey = (typeof runtimeMetrics)[number]['key']

export function formatHours(value: number | null | undefined) {
  if (value === null || value === undefined) return '–'
  if (value === 0) return '0 h'
  if (value < 0.1) return '<0.1 h'
  return `${value.toFixed(1)} h`
}

export function formatPercent(value: number | null | undefined) {
  if (value === null || value === undefined) return '–'
  return `${Math.round(value * 100)}%`
}

export function formatMinutes(value: number | null | undefined) {
  if (value === null || value === undefined) return '–'
  return `${Math.round(value)} min`
}

// Large counters, grouped: 4344.08 -> "4,344 h"
export function formatLifeHours(value: number | null | undefined) {
  if (value === null || value === undefined) return '–'
  if (value === 0) return '0 h'
  if (value < 1) return `${value.toFixed(2)} h`
  if (value < 10) return `${value.toFixed(1)} h`
  return `${Math.round(value).toLocaleString()} h`
}

export function formatTracked(value: number | null | undefined) {
  if (value === null || value === undefined) return null
  if (value < 0.1) return '< 0.1 h since tracking began'
  return `+${value.toFixed(1)} h since tracking began`
}

export function formatMoment(iso: string) {
  return new Date(iso).toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
}

export function formatHumidity(value: number | null | undefined) {
  if (value === null || value === undefined) return '–'
  return `${Math.round(value)}%`
}

// "2026-12-27" -> "12/27"
export function shortDate(isoDate: string) {
  const [, month, day] = isoDate.split('-')
  return `${Number(month)}/${Number(day)}`
}

export function formatChangeTime(iso: string) {
  return new Date(iso).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

export function describeChange(
  change: UsageChange,
  modeLabel: (mode: string) => string,
) {
  if (change.field === 'mode') {
    return {
      label: 'Mode',
      detail: `${modeLabel(change.before)} → ${modeLabel(change.after)}`,
    }
  }

  const target = formatTemp(Number(change.before))
  const next = formatTemp(Number(change.after))
  return {
    label: change.field === 'heat_setpoint' ? 'Heat target' : 'Cool target',
    detail: `${target}° → ${next}°`,
  }
}

export type WindowStats = {
  compressorHours: number
  heatingHours: number
  coolingHours: number
  fanHours: number
  backupHeatHours: number
  dutyCycle: number | null
  starts: number
  avgRunMinutes: number | null
  humidity: number | null
  coverage: number
  hasData: boolean
}

// Totals over a slice of day buckets. Days with no samples count as gaps, not zero.
export function windowStats(days: UsageDay[]): WindowStats {
  const sum = (pick: (day: UsageDay) => number) =>
    days.reduce((total, day) => total + pick(day), 0)

  const compressorHours = sum((day) => day.compressor_hours)
  const coveredHours = sum((day) => day.covered_hours)
  const starts = sum((day) => day.starts)
  const runWeighted = sum((day) => (day.avg_run_minutes ?? 0) * day.starts)

  const humidityDays = days.filter((day) => day.humidity !== null)
  const humidity =
    humidityDays.length > 0
      ? humidityDays.reduce((total, day) => total + (day.humidity ?? 0), 0) /
        humidityDays.length
      : null

  const coverage =
    days.length > 0
      ? days.reduce((total, day) => total + day.coverage, 0) / days.length
      : 0

  return {
    compressorHours,
    heatingHours: sum((day) => day.heating_hours),
    coolingHours: sum((day) => day.cooling_hours),
    fanHours: sum((day) => day.fan_hours),
    backupHeatHours: sum((day) => day.backup_heat_hours),
    dutyCycle: coveredHours > 0 ? compressorHours / coveredHours : null,
    starts,
    avgRunMinutes: starts > 0 ? runWeighted / starts : null,
    humidity,
    coverage,
    hasData: days.some((day) => day.coverage > 0),
  }
}

export type ChartDatum = { date: string; label: string } & Record<
  string,
  number | string | null
>

// One row per day. A thermostat value is null when that day has no samples, so
// charts show a gap instead of a fake zero.
export function mergeDays(
  thermostats: { thermostat_id: string; days: UsageDay[] }[],
  pick: (day: UsageDay) => number | null,
): ChartDatum[] {
  const first = thermostats[0]
  if (!first) return []

  return first.days.map((day, index) => {
    const row: ChartDatum = { date: day.date, label: shortDate(day.date) }
    for (const thermostat of thermostats) {
      const other = thermostat.days[index]
      row[thermostat.thermostat_id] =
        other && other.coverage > 0 ? pick(other) : null
    }
    return row
  })
}
