"use client";

import * as React from "react";
import { Database, Download, FlaskConical } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { download, useApi } from "@/lib/api";
import { AXIS, SERIES, STATUS_COLORS, TOOLTIP_STYLE } from "@/lib/chart";
import { cn, label } from "@/lib/utils";
import { Card, CardContent, CardDescription, CardHeader, CardTitle, ErrorState, Field, Input, PageHeader, Skeleton, Stat, Tabs } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { StatusBadge } from "@/components/shared";

interface Analytics {
  range: { start: string; end: string; scope: string };
  summary: { leads: number; qualified: number; converted: number; qualification_rate: number | null; conversion_rate: number | null };
  lead_sources: { source: string; leads: number; qualified: number }[];
  lead_statuses: { status: string; count: number }[];
  recommendations: { total: number; series: { date: string; count: number }[] };
  followups: { sent_or_simulated: number; blocked_no_consent: number; agent_notifications: number; overdue_now: number };
  appointments: { by_status: Record<string, number>; total: number; completed_viewings_leads: number; converted_after_viewing: number; viewing_conversion_rate: number | null };
  workflows: { by_workflow: { workflow: string; key: string; succeeded: number; failed: number; other: number }[]; engines: Record<string, number>; succeeded: number; failed: number };
  conversations: { series: { date: string; inbound: number; ai_replies: number }[]; by_channel: Record<string, number>; outbound_status: Record<string, number>; total_messages: number };
  content: { content_type: string; status: string; count: number }[];
}

const gstDate = (offsetDays: number) => new Date(Date.now() + 4 * 3600000 - offsetDays * 86400000).toISOString().slice(0, 10);
const short = (d: string) => new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "short" });

export default function AnalyticsPage() {
  const toast = useToast();
  const [scope, setScope] = React.useState<"all" | "recorded">("all");
  const [start, setStart] = React.useState(gstDate(29));
  const [end, setEnd] = React.useState(gstDate(0));
  const qs = new URLSearchParams({ scope, start, end }).toString();
  const { data, error, loading, reload } = useApi<Analytics>(`/analytics?${qs}`);

  const preset = (days: number) => { setStart(gstDate(days - 1)); setEnd(gstDate(0)); };
  const exportCsv = async () => {
    try { await download(`/analytics/export.csv?${qs}`, `estateflow-analytics-${scope}-${start}-${end}.csv`); }
    catch (e) { toast({ kind: "error", title: (e as Error).message }); }
  };

  const contentByType = React.useMemo(() => {
    const m: Record<string, Record<string, number>> = {};
    data?.content.forEach((c) => { m[c.content_type] = { ...(m[c.content_type] ?? {}), [c.status]: c.count }; });
    return Object.entries(m);
  }, [data]);

  return (
    <>
      <PageHeader title="Analytics & Reports" description="Performance across acquisition, qualification, engagement, viewings and automation."
        actions={<Button size="sm" variant="outline" onClick={exportCsv}><Download /> Export CSV</Button>} />

      <Card className="mb-4 p-3">
        <div className="flex flex-wrap items-end gap-3">
          <Field label="From (GST)"><Input type="date" value={start} max={end} onChange={(e) => setStart(e.target.value)} /></Field>
          <Field label="To (GST)"><Input type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)} /></Field>
          <div className="flex gap-1">{[7, 30, 90].map((d) => <Button key={d} size="sm" variant="outline" onClick={() => preset(d)}>{d}d</Button>)}</div>
          <div className="ml-auto">
            <Label>Data scope</Label>
            <Tabs value={scope} onChange={setScope} items={[{ value: "all", label: <><FlaskConical className="h-3.5 w-3.5" />All incl. demo seed</> }, { value: "recorded", label: <><Database className="h-3.5 w-3.5" />Recorded only</> }]} />
          </div>
        </div>
        <p className={cn("mt-3 rounded-lg px-3 py-2 text-xs", scope === "all" ? "bg-amber-50 text-amber-900" : "bg-emerald-50 text-emerald-900")}>
          {scope === "all"
            ? "Includes seeded DEMO DATA (fictional historical leads, viewings and workflow runs) plus everything recorded through the app."
            : "Measured results only: records created through the app — assistant chats, WhatsApp, CRM actions and workflow runs. Seeded demo history is excluded."}
        </p>
      </Card>

      {error ? <ErrorState message={error} onRetry={() => reload()} /> : loading && !data ? <Skeleton className="h-[600px] rounded-xl" /> : data && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">
            <Stat label="Leads acquired" value={data.summary.leads} />
            <Stat label="Qualification rate" value={data.summary.qualification_rate == null ? "—" : `${data.summary.qualification_rate}%`} sub={`${data.summary.qualified} qualified+`} tone="violet" />
            <Stat label="Conversion rate" value={data.summary.conversion_rate == null ? "—" : `${data.summary.conversion_rate}%`} sub={`${data.summary.converted} converted`} tone="green" />
            <Stat label="Recommendations sent" value={data.recommendations.total} tone="navy" sub="AI + workflow" />
            <Stat label="Viewing → deal" value={data.appointments.viewing_conversion_rate == null ? "—" : `${data.appointments.viewing_conversion_rate}%`} sub={`${data.appointments.converted_after_viewing}/${data.appointments.completed_viewings_leads} leads`} tone="amber" />
            <Stat label="Messages" value={data.conversations.total_messages} sub={Object.entries(data.conversations.by_channel).map(([k, v]) => `${v} ${k}`).join(" · ") || "none"} />
          </div>

          <div className="mt-4 grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader><div><CardTitle>Lead acquisition by source</CardTitle><CardDescription>Leads created in range, and how many reached qualified or beyond</CardDescription></div></CardHeader>
              <CardContent className="h-72">
                {data.lead_sources.length === 0 ? <Empty /> : (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.lead_sources.map((s) => ({ ...s, name: label(s.source) }))} layout="vertical" margin={{ left: 8, right: 16 }} barGap={2}>
                      <CartesianGrid stroke="#eef2f7" horizontal={false} />
                      <XAxis type="number" tick={AXIS} allowDecimals={false} axisLine={false} tickLine={false} />
                      <YAxis type="category" dataKey="name" tick={AXIS} width={100} axisLine={false} tickLine={false} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ fill: "#f1f5f9" }} />
                      <Legend wrapperStyle={{ fontSize: 12 }} />
                      <Bar dataKey="leads" name="Leads" fill={SERIES[0]} radius={[0, 4, 4, 0]} maxBarSize={10} />
                      <Bar dataKey="qualified" name="Qualified+" fill={SERIES[1]} radius={[0, 4, 4, 0]} maxBarSize={10} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader><div><CardTitle>AI conversation volume</CardTitle><CardDescription>Inbound customer messages and AI replies per day</CardDescription></div></CardHeader>
              <CardContent className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={data.conversations.series.map((d) => ({ ...d, label: short(d.date) }))} margin={{ left: -18, right: 12 }}>
                    <CartesianGrid stroke="#eef2f7" vertical={false} />
                    <XAxis dataKey="label" tick={AXIS} axisLine={false} tickLine={false} minTickGap={24} />
                    <YAxis tick={AXIS} allowDecimals={false} axisLine={false} tickLine={false} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Legend iconType="plainline" wrapperStyle={{ fontSize: 12 }} />
                    <Line dataKey="inbound" name="Customer messages" stroke={SERIES[0]} strokeWidth={2} dot={false} />
                    <Line dataKey="ai_replies" name="AI replies" stroke={SERIES[1]} strokeWidth={2} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>

            <Card>
              <CardHeader><div><CardTitle>Workflow success & failure</CardTitle><CardDescription>Runs per workflow in range</CardDescription></div></CardHeader>
              <CardContent className="h-72">
                {data.workflows.by_workflow.length === 0 ? <Empty /> : (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.workflows.by_workflow} layout="vertical" margin={{ left: 8, right: 16 }}>
                      <CartesianGrid stroke="#eef2f7" horizontal={false} />
                      <XAxis type="number" tick={AXIS} allowDecimals={false} axisLine={false} tickLine={false} />
                      <YAxis type="category" dataKey="workflow" tick={AXIS} width={150} axisLine={false} tickLine={false} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ fill: "#f1f5f9" }} />
                      <Legend wrapperStyle={{ fontSize: 12 }} />
                      <Bar dataKey="succeeded" name="✓ Succeeded" stackId="a" fill={STATUS_COLORS.good} maxBarSize={14} stroke="#fff" strokeWidth={1} />
                      <Bar dataKey="failed" name="✕ Failed" stackId="a" fill={STATUS_COLORS.critical} maxBarSize={14} stroke="#fff" strokeWidth={1} />
                      <Bar dataKey="other" name="In progress" stackId="a" fill={STATUS_COLORS.neutral} maxBarSize={14} radius={[0, 4, 4, 0]} stroke="#fff" strokeWidth={1} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </CardContent>
              <p className="px-5 pb-4 text-xs text-muted-foreground">
                Engines: {Object.entries(data.workflows.engines).map(([k, v]) => `${v} ${k === "n8n" ? "n8n" : "local runner"}`).join(" · ") || "no runs"}
              </p>
            </Card>

            <Card>
              <CardHeader><div><CardTitle>Property recommendation activity</CardTitle><CardDescription>Recommendation events logged on leads per day</CardDescription></div></CardHeader>
              <CardContent className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.recommendations.series.map((d) => ({ ...d, label: short(d.date) }))} margin={{ left: -18, right: 12 }}>
                    <CartesianGrid stroke="#eef2f7" vertical={false} />
                    <XAxis dataKey="label" tick={AXIS} axisLine={false} tickLine={false} minTickGap={24} />
                    <YAxis tick={AXIS} allowDecimals={false} axisLine={false} tickLine={false} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ fill: "#f1f5f9" }} />
                    <Bar dataKey="count" name="Recommendations" fill={SERIES[0]} radius={[4, 4, 0, 0]} maxBarSize={18} />
                  </BarChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>
          </div>

          <div className="mt-4 grid gap-4 lg:grid-cols-3">
            <Card>
              <CardHeader><div><CardTitle>Follow-up performance</CardTitle><CardDescription>Automated and agent follow-ups</CardDescription></div></CardHeader>
              <CardContent>
                <dl className="space-y-2 text-sm">
                  {[["WhatsApp follow-ups (sent or simulated)", data.followups.sent_or_simulated], ["Blocked — no consent", data.followups.blocked_no_consent],
                    ["Agent notifications", data.followups.agent_notifications], ["Follow-ups overdue now", data.followups.overdue_now]].map(([k, v]) => (
                    <div key={k as string} className="flex justify-between border-b pb-2 last:border-0"><dt className="text-muted-foreground">{k}</dt><dd className="font-semibold tabular-nums">{v}</dd></div>
                  ))}
                </dl>
                {Object.keys(data.conversations.outbound_status).length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-1.5 text-xs">
                    <span className="text-muted-foreground">Outbound delivery:</span>
                    {Object.entries(data.conversations.outbound_status).map(([k, v]) => <span key={k} className="flex items-center gap-1"><StatusBadge status={k} />{v}</span>)}
                  </div>
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader><div><CardTitle>Appointments</CardTitle><CardDescription>Viewings created in range by outcome</CardDescription></div></CardHeader>
              <CardContent className="space-y-2">
                {Object.keys(data.appointments.by_status).length === 0 && <Empty />}
                {Object.entries(data.appointments.by_status).map(([k, v]) => (
                  <div key={k} className="flex items-center gap-3 text-sm">
                    <span className="w-24"><StatusBadge status={k} /></span>
                    <div className="h-2 flex-1 rounded-full bg-slate-100"><div className="h-2 rounded-full bg-[#257de0]" style={{ width: `${(v / Math.max(1, data.appointments.total)) * 100}%` }} /></div>
                    <span className="w-6 text-right tabular-nums">{v}</span>
                  </div>
                ))}
              </CardContent>
            </Card>
            <Card>
              <CardHeader><div><CardTitle>Marketing content production</CardTitle><CardDescription>Generated drafts by type and review status</CardDescription></div></CardHeader>
              <CardContent>
                {contentByType.length === 0 ? <Empty /> : (
                  <table className="w-full text-xs">
                    <thead><tr className="text-left text-muted-foreground"><th className="pb-1 font-medium">Type</th><th className="pb-1 text-right font-medium">Draft</th><th className="pb-1 text-right font-medium">Approved</th><th className="pb-1 text-right font-medium">Rejected</th></tr></thead>
                    <tbody className="divide-y">
                      {contentByType.map(([t, s]) => (
                        <tr key={t}><td className="py-1.5">{label(t)}</td><td className="text-right tabular-nums">{s.draft ?? 0}</td><td className="text-right tabular-nums">{s.approved ?? 0}</td><td className="text-right tabular-nums">{s.rejected ?? 0}</td></tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </>
  );
}

function Label({ children }: { children: React.ReactNode }) {
  return <p className="mb-1.5 text-xs font-medium text-muted-foreground">{children}</p>;
}
function Empty() {
  return <div className="flex h-full min-h-24 items-center justify-center text-xs text-muted-foreground">No data in this range</div>;
}
