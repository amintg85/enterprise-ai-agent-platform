/**
 * Chart components. Colors are validated with the dataviz palette validator against this app's surfaces:
 * series-1 blue / series-2 orange pass CVD (ΔE ≥ 26) and normal-vision checks in light (#ffffff) and
 * dark (#131a26). Status is never encoded by color alone: every multi-series chart has a legend.
 */
import { Bar, BarChart, CartesianGrid, Cell, LabelList, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis, Area, AreaChart } from "recharts";
import { fmtCompact, fmtDay, fmtInt, fmtUsd } from "../lib/format";
import { useTheme } from "../lib/theme";

export function useChartColors() {
  const { resolved } = useTheme();
  return resolved === "dark"
    ? { s1: "#338ced", s2: "#e76624", neutral: "#5d6778", grid: "#263044", axis: "#3a4559", text: "#94a0b4", surface: "#131a26", fg: "#e8edf5" }
    : { s1: "#257de0", s2: "#f47230", neutral: "#9aa3b2", grid: "#e7e7e7", axis: "#c2c2c2", text: "#5b6474", surface: "#ffffff", fg: "#111827" };
}

interface TooltipRow { name?: string | number; value?: number | string; color?: string; dataKey?: string | number }
function ChartTooltip({ active, payload, label, format }: { active?: boolean; payload?: TooltipRow[]; label?: string; format: (key: string, v: number) => string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-line bg-surface px-3 py-2 text-xs shadow-lg">
      <div className="mb-1 font-medium text-fg">{label && /^\d{4}-\d{2}-\d{2}$/.test(label) ? fmtDay(label) : label}</div>
      {payload.map((row) => (
        <div key={String(row.dataKey)} className="flex items-center gap-2 text-muted">
          <span className="size-2 rounded-sm" style={{ background: row.color }} />
          <span>{row.name}</span>
          <span className="ml-auto pl-4 font-medium tabular-nums text-fg">{format(String(row.dataKey), Number(row.value))}</span>
        </div>
      ))}
    </div>
  );
}

const axisProps = (color: string) => ({ tick: { fill: color, fontSize: 11 }, tickLine: false, axisLine: false });

type Day = { date: string; completed: number; failed: number; runs: number; tokens: number; cost_usd: number };

export function RunsPerDayChart({ data, height = 240 }: { data: Day[]; height?: number }) {
  const c = useChartColors();
  const rows = data.map((d) => ({ ...d, other: Math.max(0, d.runs - d.completed - d.failed) }));
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={rows} margin={{ top: 8, right: 8, left: -18, bottom: 0 }} barCategoryGap="28%">
        <CartesianGrid vertical={false} stroke={c.grid} />
        <XAxis dataKey="date" tickFormatter={fmtDay} {...axisProps(c.text)} minTickGap={16} />
        <YAxis allowDecimals={false} {...axisProps(c.text)} />
        <Tooltip cursor={{ fill: c.grid, opacity: 0.5 }} content={<ChartTooltip format={(_, v) => fmtInt(v)} />} />
        <Legend iconType="square" iconSize={9} wrapperStyle={{ fontSize: 12, color: c.text, paddingTop: 6 }} />
        <Bar dataKey="completed" name="Completed" stackId="r" fill={c.s1} stroke={c.surface} strokeWidth={1} />
        <Bar dataKey="failed" name="Failed" stackId="r" fill={c.s2} stroke={c.surface} strokeWidth={1} />
        <Bar dataKey="other" name="Awaiting / rejected" stackId="r" fill={c.neutral} stroke={c.surface} strokeWidth={1} radius={[4, 4, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function TrendChart({ data, dataKey, name, format, height = 200 }: { data: Day[]; dataKey: "tokens" | "cost_usd"; name: string; format: (v: number) => string; height?: number }) {
  const c = useChartColors();
  const id = `grad-${dataKey}`;
  return (
    <ResponsiveContainer width="100%" height={height}>
      <AreaChart data={data} margin={{ top: 8, right: 8, left: -10, bottom: 0 }}>
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={c.s1} stopOpacity={0.28} />
            <stop offset="100%" stopColor={c.s1} stopOpacity={0.02} />
          </linearGradient>
        </defs>
        <CartesianGrid vertical={false} stroke={c.grid} />
        <XAxis dataKey="date" tickFormatter={fmtDay} {...axisProps(c.text)} minTickGap={20} />
        <YAxis tickFormatter={(v: number) => (dataKey === "cost_usd" ? `$${v < 1 ? v.toFixed(2) : fmtCompact(v)}` : fmtCompact(v))} {...axisProps(c.text)} width={56} />
        <Tooltip cursor={{ stroke: c.axis }} content={<ChartTooltip format={(_, v) => format(v)} />} />
        <Area type="monotone" dataKey={dataKey} name={name} stroke={c.s1} strokeWidth={2} fill={`url(#${id})`} activeDot={{ r: 4, stroke: c.surface, strokeWidth: 2 }} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export function CostByModelChart({ data }: { data: { model: string; cost_usd: number; calls: number }[] }) {
  const c = useChartColors();
  const height = Math.max(120, data.length * 44 + 20);
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} layout="vertical" margin={{ top: 4, right: 64, left: 8, bottom: 4 }} barCategoryGap="30%">
        <XAxis type="number" hide />
        <YAxis type="category" dataKey="model" width={130} {...axisProps(c.text)} />
        <Tooltip cursor={{ fill: c.grid, opacity: 0.5 }} content={<ChartTooltip format={(key, v) => (key === "cost_usd" ? fmtUsd(v) : fmtInt(v))} />} />
        <Bar dataKey="cost_usd" name="Cost" fill={c.s1} radius={[0, 4, 4, 0]}>
          {data.map((d) => <Cell key={d.model} fill={c.s1} />)}
          <LabelList dataKey="cost_usd" position="right" formatter={(v: unknown) => fmtUsd(Number(v))} style={{ fill: c.fg, fontSize: 11 }} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function BudgetMeter({ spent, budget }: { spent: number; budget: number }) {
  const pct = budget > 0 ? Math.min(100, (spent / budget) * 100) : 0;
  const state = pct >= 90 ? "Over 90% of budget" : pct >= 70 ? "Approaching budget" : "Within budget";
  return (
    <div>
      <div className="flex items-baseline justify-between">
        <span className="text-2xl font-semibold tabular-nums">{fmtUsd(spent)}</span>
        <span className="text-xs text-muted">of {fmtUsd(budget)} monthly budget</span>
      </div>
      <div className="mt-3 h-2 overflow-hidden rounded-full bg-subtle" role="meter" aria-valuemin={0} aria-valuemax={budget} aria-valuenow={spent} aria-label="Monthly AI spend">
        <div className={`h-full rounded-full ${pct >= 90 ? "bg-rose-500" : pct >= 70 ? "bg-amber-500" : "bg-accent"}`} style={{ width: `${Math.max(pct, 1)}%` }} />
      </div>
      <div className="mt-2 text-xs text-muted">{pct.toFixed(1)}% used · {state}</div>
    </div>
  );
}
