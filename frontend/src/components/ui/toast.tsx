"use client";

import * as React from "react";
import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";
import { cn } from "@/lib/utils";

type Kind = "success" | "error" | "info" | "warning";
interface ToastItem { id: number; kind: Kind; title: string; description?: string }

const Ctx = React.createContext<(t: Omit<ToastItem, "id">) => void>(() => {});

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = React.useState<ToastItem[]>([]);
  const push = React.useCallback((t: Omit<ToastItem, "id">) => {
    const id = Date.now() + Math.random();
    setItems((xs) => [...xs, { ...t, id }]);
    setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), t.kind === "error" ? 7000 : 4500);
  }, []);
  return (
    <Ctx.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[360px] max-w-[calc(100vw-2rem)] flex-col gap-2" aria-live="polite">
        {items.map((t) => {
          const Icon = t.kind === "success" ? CheckCircle2 : t.kind === "error" ? AlertCircle : t.kind === "warning" ? AlertCircle : Info;
          return (
            <div key={t.id} className={cn(
              "pointer-events-auto flex gap-3 rounded-xl border bg-white p-3 shadow-lg",
              t.kind === "error" && "border-red-200", t.kind === "success" && "border-emerald-200", t.kind === "warning" && "border-amber-200",
            )}>
              <Icon className={cn("mt-0.5 h-4 w-4 shrink-0",
                t.kind === "success" ? "text-emerald-600" : t.kind === "error" ? "text-red-600" : t.kind === "warning" ? "text-amber-600" : "text-blue-600")} />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium">{t.title}</p>
                {t.description && <p className="mt-0.5 text-xs text-muted-foreground break-words">{t.description}</p>}
              </div>
              <button onClick={() => setItems((xs) => xs.filter((x) => x.id !== t.id))} aria-label="Dismiss">
                <X className="h-3.5 w-3.5 text-muted-foreground" />
              </button>
            </div>
          );
        })}
      </div>
    </Ctx.Provider>
  );
}

export function useToast() {
  return React.useContext(Ctx);
}
