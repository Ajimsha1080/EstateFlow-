"use client";

import * as React from "react";
import Link from "next/link";
import {
  Activity, AlertCircle, Bot, CalendarCheck, CheckCircle2, Clock, Inbox, MessageCircle, Percent, Target, UserPlus,
  Users, Workflow, XCircle,
} from "lucide-react";
import {
  Bar, BarChart, CartesianGrid, LabelList, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { useApi } from "@/lib/api";
import { AXIS, SERIES } from "@/lib/chart";
import { fmtDateTime, label, timeAgo } from "@/lib/utils";
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle, EmptyState, ErrorState, PageHeader, Skeleton, Stat } from "@/components/ui/primitives";
import { ExecutionModal, StatusBadge } from "@/components/shared";

interface Dashboard {
  kpis: Record<string, number | null>;
  leads_over_time: { date: string; leads: number; qualified: number }[];
  lead_sources: { source: string; count: number }[];
  recent_activities: { id: number; type: string; title: string; description: string | null; actor_type: string; lead_id: number | null; created_at: string; is_demo: boolean }[];
  recent_conversations: { id: number; channel: string; customer_name: string; mode: string; handled_by: string; lead_id: number | null; last_message_at: string | null; last_message: { body: string; sender: string; status: string } | null }[];
  recent_executions: { id: number; workflow: string; status: string; engine_used: string; created_at: string; duration_ms: number | null; is_demo: boolean }[];
  pending_tasks: { type: string; title: string; due_at: string | null; overdue: boolean; link: string }[];
  demo_records: { leads: number; recorded_leads: number };
}

const ACTOR_TONE = { ai: "violet", workflow: "cyan", user: "blue", customer: "green", system: "slate" } as const;

export default function OverviewPage() {
  const { data, error, loading, reload } = useApi<Dashboard>("/dashboard");
  const [execId, setExecId] = React.useState<number | null>(null);

  if (error) return <ErrorState message={error} onRetry={() => reload()} />;
  const k = data?.kpis ?? {};
  const series = (data?.leads_over_time ?? []).map((d) => ({ ...d, label: new Date(d.date).toLocaleDateString("en-GB", { day: "numeric", month: "short" }) }));
  const sources = (data?.lead_sources ?? []).map((s) => ({ ...s, name: label(s.source) }));

  return (
    <>
      <PageHeader title="Overview" description="Live figures from the workspace database — every number below is a query, not a placeholder." />
      {data && (
        <p className="-mt-3 mb-5 text-xs text-muted-foreground">
          Includes <Badge tone="amber">DEMO DATA</Badge> {data.demo_records.leads} seeded leads and {data.demo_records.recorded_leads} leads recorded through the app.
          See <Link className="text-primary hover:underline" href="/analytics">Analytics</Link> to filter to recorded activity only.
        </p>
      )}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {loading && !data ? Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-[104px] rounded-xl" />) : (
          <>
            <Stat label="Total leads" value={k.total_leads} icon={Users} sub={`${k.new_enquiries_7d} new in last 7 days`} />
            <Stat label="Qualified leads" value={k.qualified_leads} icon={Target} tone="violet" sub="Qualified or further in pipeline" />
            <Stat label="New enquiries (7d)" value={k.new_enquiries_7d} icon={UserPlus} tone="navy" />
            <Stat label="Follow-ups pending" value={k.followups_pending} icon={Clock} tone="amber" sub={`${k.followups_overdue} overdue`} />
            <Stat label="Upcoming viewings" value={k.upcoming_viewings} icon={CalendarCheck} tone="green" />
            <Stat label="Conversion rate" value={`${k.conversion_rate}%`} icon={Percent} sub={`${k.converted} converted`} />
            <Stat label="AI conversations" value={k.ai_conversations} icon={Bot} tone="violet" sub={`${k.ai_messages} AI messages`} />
            <Stat label="Automation runs" value={k.automation_runs} icon={Workflow} tone="navy"
              sub={k.automation_success_rate == null ? "No completed runs" : `${k.automation_success_rate}% success · ${k.automation_failed} failed`} />
          </>
        )}
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <div><CardTitle>Leads over time</CardTitle><CardDescription>New leads per day (GST), last 30 days, and how many of them are now qualified</CardDescription></div>
          </CardHeader>
          <CardContent className="h-64">
            {loading && !data ? <Skeleton className="h-full" /> : (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={series} margin={{ top: 8, right: 12, left: -18, bottom: 0 }}>
                  <CartesianGrid stroke="#eef2f7" vertical={false} />
                  <XAxis dataKey="label" tick={AXIS} tickLine={false} axisLine={false} interval={4} />
                  <YAxis tick={AXIS} tickLine={false} axisLine={false} allowDecimals={false} />
                  <Tooltip contentStyle={{ borderRadius: 8, borderColor: "#e2e8f0", fontSize: 12 }} />
                  <Legend iconType="plainline" wrapperStyle={{ fontSize: 12 }} />
                  <Line type="linear" dataKey="leads" name="New leads" stroke={SERIES[0]} strokeWidth={2} dot={false} activeDot={{ r: 4 }} />
                  <Line type="linear" dataKey="qualified" name="Of which qualified" stroke={SERIES[1]} strokeWidth={2} dot={false} activeDot={{ r: 4 }} />
                </LineChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Lead sources</CardTitle><CardDescription>All leads by acquisition channel</CardDescription></div></CardHeader>
          <CardContent className="h-64">
            {loading && !data ? <Skeleton className="h-full" /> : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={sources} layout="vertical" margin={{ top: 0, right: 28, left: 8, bottom: 0 }} barCategoryGap={4}>
                  <XAxis type="number" hide />
                  <YAxis type="category" dataKey="name" tick={AXIS} tickLine={false} axisLine={false} width={100} />
                  <Tooltip cursor={{ fill: "#f1f5f9" }} contentStyle={{ borderRadius: 8, fontSize: 12 }} />
                  <Bar dataKey="count" name="Leads" fill={SERIES[0]} radius={[0, 4, 4, 0]} maxBarSize={14}>
                    <LabelList dataKey="count" position="right" style={{ fontSize: 11, fill: "#0f1b2d" }} />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader><div><CardTitle>Pending tasks</CardTitle><CardDescription>Follow-ups due, viewings to confirm, reviews</CardDescription></div></CardHeader>
          <CardContent className="space-y-1">
            {data?.pending_tasks.length === 0 && <EmptyState icon={CheckCircle2} title="All caught up" />}
            {data?.pending_tasks.map((t, i) => (
              <Link key={i} href={t.link} className="flex items-center gap-3 rounded-lg px-2 py-2 hover:bg-muted">
                {t.overdue ? <AlertCircle className="h-4 w-4 shrink-0 text-red-600" /> : <Clock className="h-4 w-4 shrink-0 text-slate-400" />}
                <span className="min-w-0 flex-1 truncate text-sm">{t.title}</span>
                {t.due_at && <span className={t.overdue ? "text-xs font-medium text-red-700" : "text-xs text-muted-foreground"}>{t.overdue ? "Overdue" : timeAgo(t.due_at)}</span>}
              </Link>
            ))}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <div><CardTitle>Recent conversations</CardTitle><CardDescription>AI assistant and WhatsApp</CardDescription></div>
            <Link href="/whatsapp" className="text-xs text-primary hover:underline">Open inbox</Link>
          </CardHeader>
          <CardContent className="space-y-1">
            {data?.recent_conversations.length === 0 && <EmptyState icon={Inbox} title="No conversations yet" />}
            {data?.recent_conversations.map((c) => (
              <Link key={c.id} href={c.channel === "whatsapp" ? `/whatsapp?c=${c.id}` : "/assistant"} className="block rounded-lg px-2 py-2 hover:bg-muted">
                <div className="flex items-center gap-2">
                  {c.channel === "whatsapp" ? <MessageCircle className="h-3.5 w-3.5 text-emerald-600" /> : <Bot className="h-3.5 w-3.5 text-violet-600" />}
                  <span className="truncate text-sm font-medium">{c.customer_name}</span>
                  {c.mode === "simulation" && <Badge tone="amber">Simulated</Badge>}
                  {c.handled_by === "human" && <Badge tone="blue">Agent</Badge>}
                  <span className="ml-auto text-[11px] text-muted-foreground">{timeAgo(c.last_message_at)}</span>
                </div>
                {c.last_message && <p className="mt-0.5 truncate pl-5 text-xs text-muted-foreground">{c.last_message.body}</p>}
              </Link>
            ))}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <div><CardTitle>Workflow executions</CardTitle><CardDescription>Latest automation runs</CardDescription></div>
            <Link href="/automation" className="text-xs text-primary hover:underline">Automation Studio</Link>
          </CardHeader>
          <CardContent className="space-y-1">
            {data?.recent_executions.map((e) => (
              <button key={e.id} onClick={() => setExecId(e.id)} className="flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left hover:bg-muted">
                {e.status === "succeeded" ? <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" /> : e.status === "failed" ? <XCircle className="h-4 w-4 shrink-0 text-red-600" /> : <Activity className="h-4 w-4 shrink-0 text-blue-600" />}
                <span className="min-w-0 flex-1 truncate text-sm">{e.workflow}</span>
                <StatusBadge status={e.status} />
                <span className="w-14 text-right text-[11px] text-muted-foreground">{timeAgo(e.created_at)}</span>
              </button>
            ))}
          </CardContent>
        </Card>
      </div>

      <Card className="mt-4">
        <CardHeader><div><CardTitle>Recent activity</CardTitle><CardDescription>CRM timeline across all leads</CardDescription></div></CardHeader>
        <CardContent>
          <div className="divide-y">
            {data?.recent_activities.map((a) => (
              <div key={a.id} className="flex items-center gap-3 py-2">
                <Badge tone={ACTOR_TONE[a.actor_type as keyof typeof ACTOR_TONE] ?? "slate"} className="w-20 justify-center">{label(a.actor_type)}</Badge>
                <div className="min-w-0 flex-1">
                  {a.lead_id ? <Link href={`/leads/${a.lead_id}`} className="text-sm hover:text-primary">{a.title}</Link> : <span className="text-sm">{a.title}</span>}
                  {a.description && <p className="truncate text-xs text-muted-foreground">{a.description}</p>}
                </div>
                {a.is_demo && <Badge tone="amber">Demo</Badge>}
                <span className="shrink-0 text-xs text-muted-foreground">{fmtDateTime(a.created_at)}</span>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
      <ExecutionModal id={execId} onClose={() => setExecId(null)} onRetried={setExecId} />
    </>
  );
}
