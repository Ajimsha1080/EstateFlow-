"use client";

import * as React from "react";
import { AlertTriangle, Inbox, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "./button";

/* ------------------------------------------------------------------ Card */
export function Card({ className, ...p }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("rounded-xl border border-zinc-200/80 bg-card shadow-card", className)} {...p} />;
}
export function CardHeader({ className, ...p }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("flex items-start justify-between gap-3 px-5 pt-5 pb-3", className)} {...p} />;
}
export function CardTitle({ className, ...p }: React.HTMLAttributes<HTMLHeadingElement>) {
  return <h3 className={cn("text-[14px] font-semibold tracking-[-0.01em] text-foreground", className)} {...p} />;
}
export function CardDescription({ className, ...p }: React.HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn("mt-0.5 text-[12.5px] leading-relaxed text-muted-foreground", className)} {...p} />;
}
export function CardContent({ className, ...p }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("px-5 pb-5", className)} {...p} />;
}

/* ------------------------------------------------------------------ Form controls */
const field =
  "w-full rounded-lg border border-zinc-200 bg-white px-3 text-[13px] text-foreground shadow-[0_1px_2px_rgba(9,9,11,0.04)] transition-[border-color,box-shadow] placeholder:text-zinc-400 hover:border-zinc-300 focus:border-primary/60 focus:outline-none focus:ring-4 focus:ring-primary/10 disabled:cursor-not-allowed disabled:bg-zinc-50 disabled:text-zinc-500";

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(
  ({ className, ...p }, ref) => <input ref={ref} className={cn(field, "h-9", className)} {...p} />,
);
Input.displayName = "Input";

export const Textarea = React.forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement>>(
  ({ className, ...p }, ref) => <textarea ref={ref} className={cn(field, "py-2 min-h-20", className)} {...p} />,
);
Textarea.displayName = "Textarea";

export const Select = React.forwardRef<HTMLSelectElement, React.SelectHTMLAttributes<HTMLSelectElement>>(
  ({ className, children, ...p }, ref) => (
    <select ref={ref} className={cn(field, "h-9 pr-8", className)} {...p}>
      {children}
    </select>
  ),
);
Select.displayName = "Select";

export function Label({ className, ...p }: React.LabelHTMLAttributes<HTMLLabelElement>) {
  return <label className={cn("text-[12px] font-medium text-zinc-600", className)} {...p} />;
}

export function Field({ label, children, hint, className }: { label: string; children: React.ReactNode; hint?: string; className?: string }) {
  return (
    <div className={cn("space-y-1.5", className)}>
      <Label>{label}</Label>
      {children}
      {hint && <p className="text-[11px] text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function Switch({ checked, onChange, disabled, label: lbl }: { checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; label?: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={lbl}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cn(
        "relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-primary/15 disabled:opacity-50",
        checked ? "bg-primary shadow-[inset_0_1px_2px_rgba(0,0,0,0.15)]" : "bg-zinc-200 shadow-[inset_0_1px_2px_rgba(0,0,0,0.08)]",
      )}
    >
      <span className={cn("inline-block h-4 w-4 rounded-full bg-white shadow transition-transform", checked ? "translate-x-4.5" : "translate-x-0.5")} />
    </button>
  );
}

/* ------------------------------------------------------------------ Badge */
const tones = {
  slate: "bg-zinc-50 text-zinc-700 ring-zinc-200",
  blue: "bg-blue-50/70 text-blue-700 ring-blue-200/70",
  navy: "bg-zinc-900 text-white ring-zinc-900",
  green: "bg-emerald-50/70 text-emerald-700 ring-emerald-200/70",
  amber: "bg-amber-50/80 text-amber-800 ring-amber-200/80",
  red: "bg-red-50/70 text-red-700 ring-red-200/70",
  violet: "bg-violet-50/70 text-violet-700 ring-violet-200/70",
  cyan: "bg-cyan-50/70 text-cyan-800 ring-cyan-200/70",
  orange: "bg-orange-50/70 text-orange-700 ring-orange-200/70",
} as const;
export type Tone = keyof typeof tones;

export function Badge({ tone = "slate", className, children }: { tone?: Tone; className?: string; children: React.ReactNode }) {
  return (
    <span className={cn("inline-flex items-center gap-1 whitespace-nowrap rounded-md px-1.5 py-[3px] text-[11px] font-medium leading-none ring-1 ring-inset", tones[tone], className)}>
      {children}
    </span>
  );
}

export const STATUS_TONE: Record<string, Tone> = {
  new: "blue", contacted: "cyan", qualified: "violet", viewing_scheduled: "amber", negotiation: "orange",
  converted: "green", lost: "slate",
  available: "green", reserved: "amber", sold: "slate", rented: "slate", off_market: "slate",
  requested: "amber", confirmed: "green", completed: "blue", cancelled: "slate", no_show: "red",
  succeeded: "green", failed: "red", running: "blue", queued: "slate", dispatched: "cyan",
  success: "green", simulated: "amber", skipped: "slate", halted: "amber",
  draft: "amber", approved: "green", rejected: "red",
  sent: "blue", delivered: "green", read: "green", received: "slate",
  connected: "green", configured: "blue", not_configured: "slate", error: "red",
};

/* ------------------------------------------------------------------ Modal (rendered in-tree, Activity-safe) */
export function Modal({
  open, onClose, title, description, children, footer, size = "md",
}: {
  open: boolean; onClose: () => void; title: string; description?: string; children: React.ReactNode;
  footer?: React.ReactNode; size?: "sm" | "md" | "lg" | "xl";
}) {
  React.useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  // Close when the route is hidden by <Activity> so it isn't open on return.
  const latest = React.useRef({ open, onClose });
  React.useEffect(() => { latest.current = { open, onClose }; });
  React.useLayoutEffect(() => () => { if (latest.current.open) latest.current.onClose(); }, []);
  if (!open) return null;
  const w = { sm: "max-w-md", md: "max-w-xl", lg: "max-w-3xl", xl: "max-w-5xl" }[size];
  return (
    <div className="animate-fade fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-zinc-950/30 p-4 pt-[8vh] backdrop-blur-[2px]" onMouseDown={onClose}>
      <div role="dialog" aria-modal="true" aria-label={title} className={cn("animate-pop w-full rounded-2xl border border-zinc-200/80 bg-white shadow-pop", w)} onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between px-6 pb-3 pt-5">
          <div>
            <h2 className="text-[15px] font-semibold tracking-[-0.01em]">{title}</h2>
            {description && <p className="mt-1 text-[12.5px] text-muted-foreground">{description}</p>}
          </div>
          <button onClick={onClose} className="-mr-1.5 rounded-lg p-1.5 text-zinc-400 transition-colors hover:bg-zinc-100 hover:text-zinc-700" aria-label="Close">
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="max-h-[70vh] overflow-y-auto px-6 pb-5 pt-2 scrollbar-thin">{children}</div>
        {footer && <div className="flex justify-end gap-2 rounded-b-2xl border-t border-zinc-100 bg-zinc-50/70 px-6 py-3.5">{footer}</div>}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ States */
export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-md bg-zinc-100", className)} />;
}

export function EmptyState({ title, description, action, icon: Icon = Inbox }: {
  title: string; description?: string; action?: React.ReactNode; icon?: React.ComponentType<{ className?: string }>;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-zinc-200 bg-white/60 px-6 py-14 text-center">
      <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-zinc-200 bg-white shadow-card"><Icon className="h-5 w-5 text-zinc-400" /></div>
      <p className="mt-4 text-sm font-semibold">{title}</p>
      {description && <p className="mt-1 max-w-sm text-[12.5px] leading-relaxed text-muted-foreground">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex items-center justify-between gap-3 rounded-xl border border-red-200/80 bg-red-50/60 px-4 py-3 text-[13px] text-red-800">
      <span className="flex items-center gap-2"><AlertTriangle className="h-4 w-4" /> {message}</span>
      {onRetry && <Button size="sm" variant="outline" onClick={onRetry}>Retry</Button>}
    </div>
  );
}

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-7 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="text-[22px] font-semibold tracking-[-0.025em] text-foreground">{title}</h1>
        {description && <p className="mt-1 max-w-2xl text-[13.5px] text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { value: T; label: React.ReactNode }[] }) {
  return (
    <div className="inline-flex rounded-lg bg-zinc-100/90 p-[3px] ring-1 ring-inset ring-zinc-200/60" role="tablist">
      {items.map((it) => (
        <button
          key={it.value}
          role="tab"
          aria-selected={value === it.value}
          onClick={() => onChange(it.value)}
          className={cn(
            "flex items-center gap-1.5 rounded-md px-3 py-1.5 text-[12.5px] font-medium transition-all",
            value === it.value ? "bg-white text-foreground shadow-[0_1px_2px_rgba(9,9,11,0.08),0_0_0_1px_rgba(9,9,11,0.04)]" : "text-zinc-500 hover:text-zinc-800",
          )}
        >
          {it.label}
        </button>
      ))}
    </div>
  );
}

export function Stat({ label: l, value, sub, icon: Icon, tone = "blue" }: {
  label: string; value: React.ReactNode; sub?: React.ReactNode; icon?: React.ComponentType<{ className?: string }>; tone?: "blue" | "navy" | "green" | "amber" | "violet" | "red";
}) {
  const t = { blue: "text-blue-600", navy: "text-zinc-700", green: "text-emerald-600",
    amber: "text-amber-600", violet: "text-violet-600", red: "text-red-600" }[tone];
  return (
    <Card className="group relative overflow-hidden p-5 transition-shadow hover:shadow-[0_4px_16px_-6px_rgba(9,9,11,0.1)]">
      <div className="flex items-center justify-between">
        <p className="text-[12.5px] font-medium text-zinc-500">{l}</p>
        {Icon && <span className={cn("flex h-7 w-7 items-center justify-center rounded-lg border border-zinc-200/80 bg-zinc-50/80", t)}><Icon className="h-3.5 w-3.5" /></span>}
      </div>
      <p className="mt-3 text-[28px] font-semibold leading-none tracking-[-0.03em] tabular-nums">{value}</p>
      {sub && <p className="mt-2 text-[12px] text-zinc-500">{sub}</p>}
    </Card>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <span className={cn("inline-block h-4 w-4 animate-spin rounded-full border-2 border-zinc-200 border-t-primary", className)} />;
}
