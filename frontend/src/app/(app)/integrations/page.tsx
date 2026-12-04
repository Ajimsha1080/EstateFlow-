"use client";

import * as React from "react";
import { Bot, Check, Database, KeyRound, Mail, MessageCircle, PlugZap, Sheet, Users, Workflow, X } from "lucide-react";
import { api, useApi } from "@/lib/api";
import { fmtDateTime } from "@/lib/utils";
import { Badge, Card, ErrorState, PageHeader, Skeleton } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { StatusBadge } from "@/components/shared";
import { useSession } from "@/components/session";

interface Integration {
  provider: string; name: string; category: string; description: string; configured: boolean; status: string;
  credentials: Record<string, boolean>; last_tested_at: string | null; last_success_at: string | null; last_error: string | null;
  enabled: boolean; active_provider?: boolean; model?: string; mode?: string; webhook_path?: string; api_version?: string;
  engine?: string; dialect?: string;
}
const ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  gemini: Bot, openai: Bot, whatsapp: MessageCircle, n8n: Workflow, postgres: Database, smtp: Mail, google_sheets: Sheet, hubspot: Users,
};

export default function IntegrationsPage() {
  const { can } = useSession();
  const toast = useToast();
  const { data, error, loading, reload, setData } = useApi<Integration[]>("/integrations");
  const [testing, setTesting] = React.useState<string | null>(null);
  const [results, setResults] = React.useState<Record<string, { ok: boolean; detail: string; latency_ms: number }>>({});

  const test = async (p: string) => {
    setTesting(p);
    try {
      const r = await api<{ ok: boolean; detail: string; latency_ms: number; integration: Integration }>(`/integrations/${p}/test`, { method: "POST" });
      setResults((x) => ({ ...x, [p]: r }));
      setData((xs) => xs?.map((i) => (i.provider === p ? r.integration : i)) ?? null);
      toast({ kind: r.ok ? "success" : "error", title: r.ok ? "Connection succeeded" : "Connection failed", description: r.detail });
    } catch (e) { toast({ kind: "error", title: "Test failed", description: (e as Error).message }); }
    finally { setTesting(null); }
  };

  return (
    <>
      <PageHeader title="Integrations" description="Connection status for every external service. Credentials are read from server environment variables and are never sent to the browser." />
      <div className="mb-4 flex items-start gap-2 rounded-xl border bg-white px-4 py-3 text-xs text-muted-foreground">
        <KeyRound className="mt-0.5 h-4 w-4 shrink-0 text-navy" />
        <p>To connect a service, set the listed variables in the backend <code>.env</code> (see <code>.env.example</code>) and restart the API. This page only reports whether each variable is present and runs a real connection test — it never displays or stores secret values.</p>
      </div>
      {error ? <ErrorState message={error} onRetry={() => reload()} /> : loading && !data ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-64 rounded-xl" />)}</div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {data!.map((i) => {
            const Icon = ICONS[i.provider] ?? PlugZap;
            const r = results[i.provider];
            return (
              <Card key={i.provider} className="flex flex-col p-5">
                <div className="flex items-start gap-3">
                  <div className="rounded-lg bg-slate-100 p-2 text-navy"><Icon className="h-5 w-5" /></div>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2"><p className="font-semibold">{i.name}</p><StatusBadge status={i.status} /></div>
                    <p className="text-[11px] uppercase tracking-wide text-muted-foreground">{i.category}</p>
                  </div>
                </div>
                <p className="mt-3 text-xs text-muted-foreground">{i.description}</p>
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {i.provider === "gemini" || i.provider === "openai" ? (
                    <>{i.active_provider ? <Badge tone="green">Active AI provider</Badge> : <Badge>Not active</Badge>}<Badge>{i.model}</Badge></>
                  ) : null}
                  {i.mode && <Badge tone={i.mode === "live" ? "green" : "amber"}>{i.mode === "live" ? "Live mode" : "Simulation mode"}</Badge>}
                  {i.engine && <Badge tone={i.engine === "n8n" ? "violet" : "amber"}>{i.engine === "n8n" ? "n8n engine" : "Local runner (simulation)"}</Badge>}
                  {i.dialect && <Badge>{i.dialect}</Badge>}
                </div>
                <div className="mt-3 space-y-1 rounded-lg bg-slate-50 p-2.5">
                  {Object.entries(i.credentials).map(([k, ok]) => (
                    <p key={k} className="flex items-center justify-between font-mono text-[11px]">
                      <span>{k}</span>
                      {ok ? <span className="flex items-center gap-0.5 text-emerald-700"><Check className="h-3 w-3" />set</span> : <span className="flex items-center gap-0.5 text-slate-400"><X className="h-3 w-3" />missing</span>}
                    </p>
                  ))}
                </div>
                <div className="mt-3 space-y-0.5 text-[11px] text-muted-foreground">
                  <p>Last tested: {fmtDateTime(i.last_tested_at)}</p>
                  <p>Last successful connection: {fmtDateTime(i.last_success_at)}</p>
                </div>
                {(r || i.last_error) && (
                  <p className={r?.ok ? "mt-2 rounded-md bg-emerald-50 px-2 py-1.5 text-[11px] text-emerald-800" : "mt-2 rounded-md bg-red-50 px-2 py-1.5 text-[11px] text-red-800"}>
                    {r ? `${r.detail}${r.ok ? ` (${r.latency_ms} ms)` : ""}` : i.last_error}
                  </p>
                )}
                <div className="mt-auto pt-4">
                  <Button size="sm" variant="outline" className="w-full" loading={testing === i.provider} disabled={!can("manager")} onClick={() => test(i.provider)}>
                    <PlugZap /> Test connection
                  </Button>
                </div>
              </Card>
            );
          })}
        </div>
      )}
    </>
  );
}
