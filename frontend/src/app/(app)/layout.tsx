import { Suspense } from "react";
import { AppShell } from "@/components/app-shell";

function ShellFallback() {
  return (
    <div className="flex min-h-screen">
      <aside className="hidden w-64 shrink-0 bg-navy lg:block" />
      <main className="flex-1 p-8"><div className="h-8 w-64 animate-pulse rounded bg-slate-200" /></main>
    </div>
  );
}

/** The shell and pages read the URL (pathname, route params) at runtime, so they stream in behind a static fallback. */
export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<ShellFallback />}>
      <AppShell>{children}</AppShell>
    </Suspense>
  );
}
