"use client";

import * as React from "react";
import Link from "next/link";
import {
  AlertTriangle, BedDouble, Building, Building2, CheckCircle2, Clock, Cpu, Home, Landmark, MinusCircle, PauseCircle,
  Ruler, Warehouse, XCircle,
} from "lucide-react";
import { api, useApi } from "@/lib/api";
import type { Execution, PropertyCard } from "@/lib/types";
import { beds, cn, fmtAED, fmtDateTime, label } from "@/lib/utils";
import { Badge, Modal, STATUS_TONE, Skeleton } from "./ui/primitives";
import { Button } from "./ui/button";
import { useToast } from "./ui/toast";

export function StatusBadge({ status, className }: { status: string; className?: string }) {
  return <Badge tone={STATUS_TONE[status] ?? "slate"} className={className}>{label(status)}</Badge>;
}

const TYPE_STYLE: Record<string, { tint: string; ink: string; Icon: React.ComponentType<{ className?: string }> }> = {
  apartment: { tint: "from-sky-50 via-white to-indigo-50", ink: "text-sky-700/70", Icon: Building2 },
  penthouse: { tint: "from-violet-50 via-white to-indigo-50", ink: "text-violet-700/70", Icon: Landmark },
  villa: { tint: "from-emerald-50 via-white to-teal-50", ink: "text-emerald-700/70", Icon: Home },
  townhouse: { tint: "from-teal-50 via-white to-cyan-50", ink: "text-teal-700/70", Icon: Warehouse },
  duplex: { tint: "from-indigo-50 via-white to-sky-50", ink: "text-indigo-700/70", Icon: Building },
  office: { tint: "from-zinc-100 via-white to-zinc-50", ink: "text-zinc-600", Icon: Building },
};

/** Listing visual. Demo listings have no photos, so we render a typed placeholder rather than stock images. */
export function PropertyThumb({ type, image, className, reference }: { type: string; image?: string | null; className?: string; reference?: string }) {
  if (image) {
    // eslint-disable-next-line @next/next/no-img-element
    return <img src={image} alt="" className={cn("object-cover", className)} />;
  }
  const s = TYPE_STYLE[type] ?? TYPE_STYLE.apartment;
  return (
    <div className={cn("relative flex items-center justify-center overflow-hidden bg-gradient-to-br", s.tint, className)}>
      <div className="absolute inset-0 opacity-60 [background-image:radial-gradient(rgba(9,9,11,0.07)_1px,transparent_1px)] [background-size:14px_14px] [mask-image:radial-gradient(ellipse_at_center,black,transparent_75%)]" />
      <div className={cn("relative flex h-11 w-11 items-center justify-center rounded-xl border border-white bg-white/80 shadow-[0_2px_8px_-2px_rgba(9,9,11,0.12)] backdrop-blur", s.ink)}>
        <s.Icon className="h-5 w-5" />
      </div>
      {reference && <span className="absolute bottom-2 left-2.5 rounded bg-white/70 px-1 font-mono text-[10px] text-zinc-500 backdrop-blur">{reference}</span>}
    </div>
  );
}

export function PropertyMiniCard({ p, children }: { p: PropertyCard; children?: React.ReactNode }) {
  return (
    <div className="overflow-hidden rounded-xl border bg-white">
      <div className="flex">
        <PropertyThumb type={p.property_type} className="h-auto w-24 shrink-0" />
        <div className="min-w-0 flex-1 p-3">
          <div className="flex items-start justify-between gap-2">
            <Link href={`/properties/${p.id}`} className="truncate text-sm font-semibold hover:text-primary">{p.title}</Link>
            <span className="shrink-0 font-mono text-[10px] text-muted-foreground">{p.reference}</span>
          </div>
          <p className="text-xs text-muted-foreground">{p.community ? `${p.community}, ` : ""}{p.location}</p>
          <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
            <span className="font-semibold text-foreground">{fmtAED(p.price_aed, p.listing_type === "rent")}</span>
            <span className="flex items-center gap-1 text-muted-foreground"><BedDouble className="h-3 w-3" />{beds(p.bedrooms)}</span>
            <span className="flex items-center gap-1 text-muted-foreground"><Ruler className="h-3 w-3" />{p.size_sqft.toLocaleString()} sqft</span>
          </div>
          {children}
        </div>
      </div>
    </div>
  );
}

const STEP_ICON: Record<string, React.ComponentType<{ className?: string }>> = {
  success: CheckCircle2, simulated: AlertTriangle, failed: XCircle, skipped: MinusCircle, halted: PauseCircle,
};
const STEP_COLOR: Record<string, string> = {
  success: "text-emerald-600", simulated: "text-amber-600", failed: "text-red-600", skipped: "text-slate-400", halted: "text-amber-600",
};

export function EngineBadge({ engine }: { engine: string }) {
  return engine === "n8n"
    ? <Badge tone="violet"><Cpu className="h-3 w-3" />n8n</Badge>
    : <Badge tone="slate" className="whitespace-nowrap"><Cpu className="h-3 w-3" />Local runner (simulation)</Badge>;
}

export function ExecutionModal({ id, onClose, onRetried }: { id: number | null; onClose: () => void; onRetried?: (newId: number) => void }) {
  const { data: ex, loading, reload } = useApi<Execution>(id ? `/workflow-executions/${id}` : null, [id]);
  const toast = useToast();
  const [retrying, setRetrying] = React.useState(false);

  React.useEffect(() => {
    if (!ex || !["queued", "running", "dispatched"].includes(ex.status)) return;
    const t = setTimeout(() => reload(true), 1500);
    return () => clearTimeout(t);
  }, [ex, reload]);

  const retry = async () => {
    if (!ex) return;
    setRetrying(true);
    try {
      const r = await api<{ execution_id: number }>(`/workflow-executions/${ex.id}/retry`, { method: "POST" });
      toast({ kind: "info", title: `Retry queued as run #${r.execution_id}` });
      onRetried?.(r.execution_id);
    } catch (e) {
      toast({ kind: "error", title: "Retry failed", description: (e as Error).message });
    } finally {
      setRetrying(false);
    }
  };

  return (
    <Modal open={id !== null} onClose={onClose} size="lg" title={ex ? `${ex.workflow} — run #${ex.id}` : "Execution"}
      description={ex ? `${label(ex.trigger_event)} · triggered by ${ex.triggered_by}${ex.attempt > 1 ? ` · attempt ${ex.attempt}` : ""}` : undefined}
      footer={ex?.status === "failed" ? <Button onClick={retry} loading={retrying}>Retry execution</Button> : undefined}>
      {loading || !ex ? (
        <div className="space-y-3"><Skeleton className="h-6" /><Skeleton className="h-24" /></div>
      ) : (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={ex.status} />
            <EngineBadge engine={ex.engine_used} />
            {ex.is_demo && <Badge tone="amber">Seeded demo run</Badge>}
            <span className="text-xs text-muted-foreground"><Clock className="mr-1 inline h-3 w-3" />{fmtDateTime(ex.created_at)}{ex.duration_ms != null && ` · ${ex.duration_ms} ms`}</span>
            {ex.entity_type && ex.entity_id && (
              <Link className="text-xs text-primary hover:underline"
                href={ex.entity_type === "lead" ? `/leads/${ex.entity_id}` : ex.entity_type === "property" ? `/properties/${ex.entity_id}` : "/appointments"}>
                {label(ex.entity_type)} #{ex.entity_id}
              </Link>
            )}
          </div>
          {ex.engine_used !== "n8n" && (
            <p className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-muted-foreground">
              Executed by the local runner because n8n is not configured for this workflow. CRM updates are real; outbound
              messages are only sent where that channel is configured — otherwise they are recorded as <b>simulated</b>.
            </p>
          )}
          {ex.error && <p className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{ex.error}</p>}
          <ol className="relative space-y-3 border-l border-slate-200 pl-5">
            {(ex.steps ?? []).map((s, i) => {
              const Icon = STEP_ICON[s.status] ?? CheckCircle2;
              return (
                <li key={i} className="relative">
                  <span className="absolute -left-[27px] top-0.5 rounded-full bg-white"><Icon className={cn("h-4 w-4", STEP_COLOR[s.status])} /></span>
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-sm font-medium">{s.name}</p>
                    <StatusBadge status={s.status} />
                    {s.duration_ms != null && <span className="text-[11px] text-muted-foreground">{s.duration_ms} ms</span>}
                    {s.engine === "n8n" && <Badge tone="violet">via n8n</Badge>}
                  </div>
                  {s.detail && <p className="mt-0.5 text-xs text-muted-foreground">{s.detail}</p>}
                  {s.output && Object.keys(s.output).length > 0 && (
                    <details className="mt-1">
                      <summary className="cursor-pointer text-[11px] text-primary">Step output</summary>
                      <pre className="mt-1 max-h-48 overflow-auto rounded-md bg-slate-950 p-2 text-[11px] text-slate-100 scrollbar-thin">{JSON.stringify(s.output, null, 2)}</pre>
                    </details>
                  )}
                </li>
              );
            })}
            {(ex.steps ?? []).length === 0 && <li className="text-sm text-muted-foreground">No steps recorded yet ({ex.status}).</li>}
          </ol>
          <details>
            <summary className="cursor-pointer text-xs text-primary">Input & output payload</summary>
            <pre className="mt-1 max-h-60 overflow-auto rounded-md bg-slate-950 p-2 text-[11px] text-slate-100 scrollbar-thin">{JSON.stringify({ input: ex.input, output: ex.output }, null, 2)}</pre>
          </details>
        </div>
      )}
    </Modal>
  );
}

export function ScoreBar({ score }: { score: number }) {
  const color = score >= 60 ? "bg-emerald-500" : score >= 35 ? "bg-amber-500" : "bg-slate-400";
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-14 rounded-full bg-slate-200"><div className={cn("h-1.5 rounded-full", color)} style={{ width: `${score}%` }} /></div>
      <span className="text-xs tabular-nums text-muted-foreground">{score}</span>
    </div>
  );
}
