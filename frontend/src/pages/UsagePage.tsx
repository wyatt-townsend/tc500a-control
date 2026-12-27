import { useState } from 'react'
import { Link } from 'react-router'
import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowLeft01Icon } from '@hugeicons/core-free-icons'
import {
  CartesianGrid,
  Line,
  LineChart,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { TooltipContentProps } from 'recharts'
import { errorMessage } from '@/api/client'
import type {
  SystemMode,
  ThermostatUsage,
  UsageDay,
} from '@/api/client'
import { cn } from '@/lib/utils'
import { buttonVariants } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { ChartContainer, type ChartConfig } from '@/components/ui/chart'
import { displayName, formatTemp, modeStyles } from '@/lib/display'
import {
  describeChange,
  formatChangeTime,
  formatHours,
  formatHumidity,
  formatLifeHours,
  formatMinutes,
  formatMoment,
  formatPercent,
  formatTracked,
  mergeDays,
  runtimeMetrics,
  shortDate,
  thermostatColor,
  windowStats,
  type RuntimeMetricKey,
  type WindowStats,
} from '@/lib/usage'
import { useUsageHistory } from '@/hooks/useUsageHistory'

const rangeOptions = [7, 30, 90] as const
type RangeDays = (typeof rangeOptions)[number]

type Series = {
  key: string
  label: string
  color: string
  dashed?: boolean
}

type Stats = {
  thermostat: ThermostatUsage
  today: WindowStats
  last7: WindowStats
}

function modeLabel(mode: string) {
  if (mode in modeStyles) return modeStyles[mode as SystemMode].label
  return mode
}

function UsageTooltip({
  active,
  payload,
  label,
  format,
}: TooltipContentProps & {
  format: (value: number | null | undefined) => string
}) {
  if (!active || !payload?.length) return null

  return (
    <div className="grid min-w-32 gap-1.5 rounded-lg border border-border/50 bg-background px-2.5 py-1.5 text-xs shadow-xl">
      {label != null && <div className="font-medium">{label}</div>}
      {payload.map((item) => (
        <div
          key={String(item.dataKey)}
          className="flex items-center justify-between gap-3"
        >
          <span className="flex items-center gap-1.5 text-muted-foreground">
            <span
              className="size-2 shrink-0 rounded-[2px]"
              style={{ backgroundColor: item.color ?? item.stroke }}
            />
            {item.name}
          </span>
          <span className="font-mono font-medium tabular-nums">
            {format(Number(item.value))}
          </span>
        </div>
      ))}
    </div>
  )
}

function Legend({ series }: { series: Series[] }) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
      {series.map((item) => (
        <span key={item.key} className="flex items-center gap-1.5">
          <span
            className="h-0.5 w-4 rounded-full"
            style={{
              backgroundColor: item.dashed ? undefined : item.color,
              backgroundImage: item.dashed
                ? `repeating-linear-gradient(90deg, ${item.color} 0 4px, transparent 4px 7px)`
                : undefined,
            }}
          />
          {item.label}
        </span>
      ))}
    </div>
  )
}

type DailyChartProps = {
  data: Record<string, number | string | null>[]
  series: Series[]
  format: (value: number | null | undefined) => string
  yTickFormat?: (value: number) => string
}

function DailyChart({ data, series, format, yTickFormat }: DailyChartProps) {
  const config: ChartConfig = Object.fromEntries(
    series.map((item) => [item.key, { label: item.label, color: item.color }]),
  )

  return (
    <ChartContainer config={config} className="aspect-auto h-60 w-full">
      <LineChart data={data} margin={{ left: -8, right: 8, top: 8, bottom: 0 }}>
        <CartesianGrid vertical={false} />
        <XAxis
          dataKey="label"
          tickLine={false}
          axisLine={false}
          minTickGap={16}
        />
        <YAxis
          width={48}
          tickLine={false}
          axisLine={false}
          tickFormatter={yTickFormat}
        />
        <Tooltip
          content={(props) => <UsageTooltip {...props} format={format} />}
        />
        {series.map((item) => (
          <Line
            key={item.key}
            dataKey={item.key}
            name={item.label}
            stroke={`var(--color-${item.key})`}
            strokeWidth={2}
            strokeDasharray={item.dashed ? '4 4' : undefined}
            dot={false}
            connectNulls={false}
            isAnimationActive={false}
          />
        ))}
      </LineChart>
    </ChartContainer>
  )
}

function LifetimeCard({
  allIds,
  thermostats,
}: {
  allIds: string[]
  thermostats: ThermostatUsage[]
}) {
  const rows = [
    {
      label: 'Fan run time',
      value: (t: ThermostatUsage) => t.lifetime.fan_hours,
      tracked: (t: ThermostatUsage) => t.lifetime.fan_hours_tracked,
    },
    {
      label: 'Compressor run time',
      value: (t: ThermostatUsage) => t.lifetime.compressor_hours,
      tracked: (t: ThermostatUsage) => t.lifetime.compressor_hours_tracked,
    },
    {
      label: 'Backup heat run time',
      value: (t: ThermostatUsage) => t.lifetime.backup_heat_hours,
      tracked: (t: ThermostatUsage) => t.lifetime.backup_heat_hours_tracked,
    },
  ]

  const withLifetime = thermostats.filter((t) => t.lifetime.ts !== null)
  if (withLifetime.length === 0) return null

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Lifetime totals</CardTitle>
        <CardDescription>
          Total hours each thermostat has recorded since it was made, not a
          date range.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3 sm:grid-cols-2">
        {withLifetime.map((thermostat) => {
          const { lifetime } = thermostat
          const fan = lifetime.fan_hours
          const compressor = lifetime.compressor_hours
          const share =
            fan !== null && fan > 0 && compressor !== null
              ? compressor / fan
              : null

          return (
            <div
              key={thermostat.thermostat_id}
              className="flex flex-col gap-2 rounded-lg border p-3"
            >
              <div className="flex items-center gap-1.5 text-sm font-medium">
                <span
                  className="size-2 rounded-full"
                  style={{
                    backgroundColor: thermostatColor(
                      allIds,
                      thermostat.thermostat_id,
                    ),
                  }}
                />
                <span className="capitalize">
                  {displayName(thermostat.thermostat_id)}
                </span>
              </div>

              <div className="flex flex-col divide-y text-sm">
                {rows.map((row) => {
                  const trackedText = formatTracked(row.tracked(thermostat))
                  return (
                    <div
                      key={row.label}
                      className="flex items-baseline justify-between gap-2 py-2"
                    >
                      <span className="text-muted-foreground">{row.label}</span>
                      <span className="text-right">
                        <span className="block text-lg font-medium tabular-nums">
                          {formatLifeHours(row.value(thermostat))}
                        </span>
                        {trackedText && (
                          <span className="block text-[0.625rem] text-muted-foreground">
                            {trackedText}
                          </span>
                        )}
                      </span>
                    </div>
                  )
                })}
              </div>

              {share !== null && (
                <p className="text-xs text-muted-foreground">
                  Compressor ran during {formatPercent(share)} of fan hours.
                </p>
              )}

              <p className="text-[0.625rem] text-muted-foreground">
                As of {lifetime.ts && formatMoment(lifetime.ts)}
                {lifetime.tracked_since &&
                  ` · tracking since ${formatMoment(lifetime.tracked_since)}`}
              </p>
            </div>
          )
        })}
      </CardContent>
    </Card>
  )
}

function AtAGlance({ allIds, stats }: { allIds: string[]; stats: Stats[] }) {
  const rows: {
    label: string
    value: (stat: Stats) => string
  }[] = [
    {
      label: 'Heating & cooling, today',
      value: ({ today }) =>
        today.hasData ? formatHours(today.compressorHours) : '–',
    },
    {
      label: 'Heating & cooling, last 7 days',
      value: ({ last7 }) =>
        last7.hasData ? formatHours(last7.compressorHours) : '–',
    },
    {
      label: 'Share of time running',
      value: ({ last7 }) => formatPercent(last7.dutyCycle),
    },
    {
      label: 'Times started, last 7 days',
      value: ({ last7 }) => (last7.hasData ? String(last7.starts) : '–'),
    },
    {
      label: 'Typical run length',
      value: ({ last7 }) => formatMinutes(last7.avgRunMinutes),
    },
    {
      label: 'Fan, last 7 days',
      value: ({ last7 }) => (last7.hasData ? formatHours(last7.fanHours) : '–'),
    },
    {
      label: 'Backup heat, last 7 days',
      value: ({ last7 }) =>
        last7.hasData ? formatHours(last7.backupHeatHours) : '–',
    },
    {
      label: 'Indoor humidity',
      value: ({ last7 }) => formatHumidity(last7.humidity),
    },
    {
      label: 'Data coverage, last 7 days',
      value: ({ last7 }) => formatPercent(last7.coverage),
    },
  ]

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">At a glance</CardTitle>
        <CardDescription>
          Last 7 days, the same numbers side by side.
        </CardDescription>
      </CardHeader>
      <CardContent className="px-0">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b">
                <th className="px-4 pb-2 text-left font-normal text-muted-foreground">
                  Measure
                </th>
                {stats.map(({ thermostat }) => (
                  <th
                    key={thermostat.thermostat_id}
                    className="px-4 pb-2 text-right font-medium"
                  >
                    <span className="inline-flex items-center gap-1.5">
                      <span
                        className="size-2 rounded-full"
                        style={{
                          backgroundColor: thermostatColor(
                            allIds,
                            thermostat.thermostat_id,
                          ),
                        }}
                      />
                      <span className="capitalize">
                        {displayName(thermostat.thermostat_id)}
                      </span>
                    </span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.label} className="border-b last:border-0">
                  <td className="px-4 py-2 text-muted-foreground">
                    {row.label}
                  </td>
                  {stats.map((stat) => (
                    <td
                      key={stat.thermostat.thermostat_id}
                      className="px-4 py-2 text-right tabular-nums"
                    >
                      {row.value(stat)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </CardContent>
    </Card>
  )
}

function ComfortCard({
  thermostat,
  color,
}: {
  thermostat: ThermostatUsage
  color: string
}) {
  const data = thermostat.days.map((day: UsageDay) => ({
    date: day.date,
    label: shortDate(day.date),
    room: day.coverage > 0 ? day.space_temp : null,
    heat: day.coverage > 0 ? day.heat_setpoint : null,
    cool: day.coverage > 0 ? day.cool_setpoint : null,
  }))

  const series: Series[] = [
    { key: 'room', label: 'Room', color },
    { key: 'heat', label: 'Heat target', color: 'var(--heat)', dashed: true },
    { key: 'cool', label: 'Cool target', color: 'var(--cool)', dashed: true },
  ]

  const hasData = thermostat.days.some((day) => day.coverage > 0)

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm capitalize">
          {displayName(thermostat.thermostat_id)}
        </CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {hasData ? (
          <>
            <DailyChart
              data={data}
              series={series}
              format={(value) =>
                value == null ? '–' : `${formatTemp(value)}°`
              }
              yTickFormat={(value) => `${value}°`}
            />
            <Legend series={series} />
          </>
        ) : (
          <p className="py-16 text-center text-sm text-muted-foreground">
            No data in this range.
          </p>
        )}
      </CardContent>
    </Card>
  )
}

function ChangesCard({ thermostats }: { thermostats: ThermostatUsage[] }) {
  const total = thermostats.reduce((sum, t) => sum + t.changes.length, 0)

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Setting changes</CardTitle>
        <CardDescription>
          Mode and target changes that may explain a jump in usage.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {total === 0 ? (
          <p className="text-sm text-muted-foreground">
            No setting changes in this range.
          </p>
        ) : (
          <div className="flex max-h-80 flex-col gap-4 overflow-y-auto">
            {thermostats.map((thermostat) => (
              <div
                key={thermostat.thermostat_id}
                className="flex flex-col gap-1"
              >
                <span className="text-xs font-medium text-muted-foreground capitalize">
                  {displayName(thermostat.thermostat_id)}
                </span>
                {[...thermostat.changes].reverse().map((change, index) => {
                  const { label, detail } = describeChange(change, modeLabel)
                  return (
                    <div
                      key={`${change.ts}-${change.field}-${index}`}
                      className="flex items-baseline justify-between gap-3 border-b py-1.5 text-sm last:border-0"
                    >
                      <span className="text-muted-foreground">
                        {formatChangeTime(change.ts)}
                      </span>
                      <span>
                        <span className="text-muted-foreground">{label}: </span>
                        {detail}
                      </span>
                    </div>
                  )
                })}
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  )
}

type UsageContentProps = {
  days: RangeDays
  shown: string[] | null
}

function UsageContent({ days, shown }: UsageContentProps) {
  const { data, error, isPending } = useUsageHistory(days)
  const [metric, setMetric] = useState<RuntimeMetricKey>('compressor_hours')

  if (isPending) {
    return (
      <div className="flex flex-col gap-4">
        <Skeleton className="h-64 w-full rounded-xl" />
        <Skeleton className="h-72 w-full rounded-xl" />
      </div>
    )
  }

  if (error) {
    return <p className="text-sm text-destructive">{errorMessage(error)}</p>
  }

  if (!data) return null

  const allIds = data.thermostats.map((t) => t.thermostat_id)
  const visibleIds = shown ?? allIds
  const visible = data.thermostats.filter((t) =>
    visibleIds.includes(t.thermostat_id),
  )

  if (visible.length === 0) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-sm text-muted-foreground">
          Pick at least one thermostat to compare.
        </CardContent>
      </Card>
    )
  }

  const stats: Stats[] = visible.map((thermostat) => ({
    thermostat,
    today: windowStats(thermostat.days.slice(-1)),
    last7: windowStats(thermostat.days.slice(-7)),
  }))

  const hasAnyData = visible.some((t) => t.totals.coverage > 0)

  const lowCoverage = visible.some(
    (t) => t.totals.coverage > 0 && t.totals.coverage < 0.9,
  )

  const runtimeSeries: Series[] = visible.map((t) => ({
    key: t.thermostat_id,
    label: displayName(t.thermostat_id),
    color: thermostatColor(allIds, t.thermostat_id),
  }))
  const runtimeData = mergeDays(visible, (day) => day[metric])
  const humidityData = mergeDays(visible, (day) => day.humidity)

  if (!hasAnyData) {
    return (
      <div className="flex flex-col gap-4">
        <LifetimeCard allIds={allIds} thermostats={visible} />
        <Card>
          <CardContent className="flex flex-col gap-2 py-10 text-center text-sm text-muted-foreground">
            <span>No usage data in this date range yet.</span>
            <span>Samples save every minute once the backend runs.</span>
          </CardContent>
        </Card>
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-4">
      <LifetimeCard allIds={allIds} thermostats={visible} />
      <AtAGlance allIds={allIds} stats={stats} />

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Run time</CardTitle>
          <CardDescription>
            Hours per day. Pick a measure to compare.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <ToggleGroup
            aria-label="Measure"
            className="flex-wrap"
            spacing={1}
            value={[metric]}
            onValueChange={(value) => {
              const next = value[0] as RuntimeMetricKey | undefined
              if (next && runtimeMetrics.some((m) => m.key === next)) {
                setMetric(next)
              }
            }}
          >
            {runtimeMetrics.map((item) => (
              <ToggleGroupItem
                key={item.key}
                value={item.key}
                className="h-8 rounded-lg px-2.5 text-xs"
              >
                {item.label}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
          <DailyChart
            data={runtimeData}
            series={runtimeSeries}
            format={formatHours}
            yTickFormat={(value) => `${value} h`}
          />
          <Legend series={runtimeSeries} />
        </CardContent>
      </Card>

      <div className="flex flex-col gap-4">
        <h2 className="text-sm font-medium text-muted-foreground">
          Room temperature vs target
        </h2>
        <div className="grid gap-4 md:grid-cols-2">
          {visible.map((thermostat) => (
            <ComfortCard
              key={thermostat.thermostat_id}
              thermostat={thermostat}
              color={thermostatColor(allIds, thermostat.thermostat_id)}
            />
          ))}
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Indoor humidity</CardTitle>
          <CardDescription>Daily average, in percent.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <DailyChart
            data={humidityData}
            series={runtimeSeries}
            format={formatHumidity}
            yTickFormat={(value) => `${value}%`}
          />
          <Legend series={runtimeSeries} />
        </CardContent>
      </Card>

      <ChangesCard thermostats={visible} />

      {lowCoverage && (
        <p className="text-xs text-muted-foreground">
          Some readings are missing in this range. Coverage is the share of
          expected readings saved; missing readings are left out, not counted as
          zero.
        </p>
      )}
    </div>
  )
}

function UsagePage() {
  const [days, setDays] = useState<RangeDays>(7)
  const [shown, setShown] = useState<string[] | null>(null)
  const { data } = useUsageHistory(days)
  const allIds = data?.thermostats.map((t) => t.thermostat_id) ?? []

  return (
    <div className="mx-auto flex min-h-dvh max-w-3xl flex-col gap-4 px-3 pt-[env(safe-area-inset-top)] pb-[calc(env(safe-area-inset-bottom)+1rem)] md:px-6">
      <header className="flex h-12 items-center gap-1">
        <Link
          to="/"
          aria-label="Back to thermostats"
          className={cn(
            buttonVariants({ variant: 'ghost', size: 'icon-lg' }),
            '-ml-2 size-11 rounded-full',
          )}
        >
          <HugeiconsIcon icon={ArrowLeft01Icon} size={20} />
        </Link>
        <h1 className="text-base font-medium">Usage</h1>
        <ToggleGroup
          aria-label="Date range"
          className="ml-auto"
          spacing={1}
          value={[String(days)]}
          onValueChange={(value) => {
            const next = Number(value[0])
            if (rangeOptions.includes(next as RangeDays)) {
              setDays(next as RangeDays)
            }
          }}
        >
          {rangeOptions.map((option) => (
            <ToggleGroupItem
              key={option}
              value={String(option)}
              className="h-8 px-2.5 text-xs"
            >
              {option} days
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      </header>

      {allIds.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-muted-foreground">Show</span>
          <ToggleGroup
            multiple
            aria-label="Thermostats"
            spacing={1}
            value={shown ?? allIds}
            onValueChange={(value) => setShown(value)}
          >
            {allIds.map((id) => (
              <ToggleGroupItem
                key={id}
                value={id}
                className="h-8 rounded-lg px-2.5 text-xs"
              >
                <span
                  className="size-2 rounded-full"
                  style={{ backgroundColor: thermostatColor(allIds, id) }}
                />
                <span className="capitalize">{displayName(id)}</span>
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
        </div>
      )}

      <UsageContent days={days} shown={shown} />
    </div>
  )
}

export default UsagePage
