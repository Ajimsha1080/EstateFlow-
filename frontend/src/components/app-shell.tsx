"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  BarChart3, Bot, Building2, CalendarDays, CheckCircle2, Circle, Compass, LayoutDashboard, LogOut, Megaphone,
  ChevronRight, Menu, MessageCircle, Plug, Settings, Users, Workflow, X,
} from "lucide-react";
import { api } from "@/lib/api";
import type { Me } from "@/lib/types";
import { cn } from "@/lib/utils";
import { BrandLogo } from "@/components/brand-logo";
import { Spinner } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { SessionContext } from "./session";

const NAV_GROUPS = [
  { title: null, items: [
    { href: "/overview", label: "Overview", icon: LayoutDashboard },
    { href: "/assistant", label: "AI Assistant", icon: Bot },
  ] },
  { title: "Sales", items: [
    { href: "/leads", label: "Lead Management", icon: Users },
    { href: "/properties", label: "Property Management", icon: Building2 },
    { href: "/appointments", label: "Appointments", icon: CalendarDays },
  ] },
  { title: "Automation", items: [
    { href: "/whatsapp", label: "WhatsApp Automation", icon: MessageCircle },
    { href: "/automation", label: "Automation Studio", icon: Workflow },
    { href: "/marketing", label: "AI Marketing Studio", icon: Megaphone },
  ] },
  { title: "Insights", items: [
    { href: "/analytics", label: "Analytics & Reports", icon: BarChart3 },
  ] },
  { title: "Workspace", items: [
    { href: "/integrations", label: "Integrations", icon: Plug },
    { href: "/settings", label: "Settings", icon: Settings },
  ] },
];
const NAV = NAV_GROUPS.flatMap((g) => g.items);

const DEMO_STEPS = [
  { href: "/assistant", title: "Open the AI Assistant", hint: "Sidebar → AI Assistant." },
  { href: "/assistant", title: "Submit a property enquiry", hint: "Click the suggested prompt: “2-bedroom apartment in Dubai Marina, AED 2 million”." },
  { href: "/assistant", title: "See budget & location understood", hint: "The right panel shows the structured extraction (location, beds, budget)." },
  { href: "/assistant", title: "View recommended properties", hint: "Cards are real database listings with match reasons." },
  { href: "/assistant", title: "Create a qualified lead", hint: "Reply with a name and phone, e.g. “I'm Sarah Thompson, +971 50 555 1234”." },
  { href: "/leads", title: "Inspect the lead in the CRM", hint: "Open the lead: score breakdown, AI summary, timeline." },
  { href: "/automation", title: "Run the new-lead automation", hint: "Automation Studio → New Lead Automation → Run, pick the lead." },
  { href: "/automation", title: "Inspect the workflow execution", hint: "Open the run to see each step, its status and timing." },
  { href: "/marketing", title: "Generate a marketing caption", hint: "Pick a property → Instagram caption → Generate." },
  { href: "/analytics", title: "Inspect recorded activity", hint: "Switch scope to “Recorded only” to exclude seeded demo data." },
];

function GuidedDemo({ open, onClose }: { open: boolean; onClose: () => void }) {
  return open ? <GuidedDemoPanel onClose={onClose} /> : null;
}

function readSteps(): number[] {
  try { return JSON.parse(localStorage.getItem("ef_demo_steps") ?? "[]"); } catch { return []; }
}

function GuidedDemoPanel({ onClose }: { onClose: () => void }) {
  const [done, setDone] = React.useState<number[]>(readSteps);
  const toggle = (i: number) => {
    const next = done.includes(i) ? done.filter((x) => x !== i) : [...done, i];
    setDone(next);
    localStorage.setItem("ef_demo_steps", JSON.stringify(next));
  };
  return (
    <div className="animate-fade fixed inset-0 z-40 flex justify-end bg-zinc-950/20 backdrop-blur-[1px]" onMouseDown={onClose}>
      <aside className="animate-slide-in m-2 h-[calc(100%-1rem)] w-full max-w-sm overflow-y-auto rounded-2xl border border-zinc-200/80 bg-white shadow-pop" onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between px-5 pb-3 pt-5">
          <div>
            <div className="mb-2 flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-sm"><Compass className="h-4 w-4" /></div>
            <h2 className="text-[15px] font-semibold tracking-[-0.01em]">Guided demo</h2>
            <p className="text-[12.5px] text-muted-foreground">Enquiry → lead → automation → analytics in 10 steps</p>
          </div>
          <button onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-700"><X className="h-4 w-4" /></button>
        </div>
        <div className="px-5 pb-5">
          <div className="mb-1 flex justify-between text-[11px] font-medium text-zinc-500"><span>Progress</span><span className="tabular-nums">{done.length}/{DEMO_STEPS.length}</span></div>
          <div className="mb-4 h-1.5 rounded-full bg-zinc-100">
            <div className="h-1.5 rounded-full bg-gradient-to-r from-indigo-500 to-violet-500 transition-all" style={{ width: `${(done.length / DEMO_STEPS.length) * 100}%` }} />
          </div>
          <ol className="space-y-0.5">
            {DEMO_STEPS.map((s, i) => (
              <li key={i} className="flex gap-3 rounded-xl p-2.5 transition-colors hover:bg-zinc-50">
                <button onClick={() => toggle(i)} aria-label={`Mark step ${i + 1} done`} className="mt-0.5">
                  {done.includes(i) ? <CheckCircle2 className="h-[18px] w-[18px] text-indigo-600" /> : <Circle className="h-[18px] w-[18px] text-zinc-300" />}
                </button>
                <div className="min-w-0">
                  <Link href={s.href} onClick={onClose} className={cn("text-[13px] font-medium hover:text-primary", done.includes(i) && "text-zinc-400 line-through decoration-zinc-300")}>
                    {s.title}
                  </Link>
                  <p className="mt-0.5 text-[12px] leading-relaxed text-zinc-500">{s.hint}</p>
                </div>
              </li>
            ))}
          </ol>
          <Button variant="ghost" size="sm" className="mt-3" onClick={() => { setDone([]); localStorage.removeItem("ef_demo_steps"); }}>
            Reset progress
          </Button>
        </div>
      </aside>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const [me, setMe] = React.useState<Me | null>(null);
  const [mobileNav, setMobileNav] = React.useState(false);
  const [demoOpen, setDemoOpen] = React.useState(false);
  const pathname = usePathname();
  const router = useRouter();

  React.useEffect(() => {
    api<Me>("/auth/me").then(setMe).catch(() => router.replace("/login"));
  }, [router]);

  if (!me) {
    return <div className="flex h-screen items-center justify-center"><Spinner className="h-5 w-5" /></div>;
  }

  const logout = async () => {
    await api("/auth/logout", { method: "POST" }).catch(() => {});
    // Full reload on sign-out so no customer data from this session stays in memory.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    // ?signin shows the account picker instead of re-opening the demo automatically.
    window.location.href = "/login?signin";
  };

  const initials = me.user.full_name.split(" ").map((p) => p[0]).slice(0, 2).join("");
  const current = NAV.find(({ href }) => pathname === href || pathname.startsWith(href + "/"));

  const sidebar = (
    <nav className="flex h-full flex-col border-r border-zinc-200/80 bg-zinc-50/80 backdrop-blur">
      <div className="flex items-center gap-2.5 px-4 pb-4 pt-5">
        <BrandLogo size="sm" />
        <div className="min-w-0">
          <p className="text-[13.5px] font-semibold tracking-[-0.01em] text-zinc-900">EstateFlow AI</p>
          <p className="truncate text-[11.5px] text-zinc-500">{me.workspace.name}</p>
        </div>
      </div>
      <div className="flex-1 overflow-y-auto px-2.5 pb-3 scrollbar-thin">
        {NAV_GROUPS.map((g, gi) => (
          <div key={gi} className={cn(gi > 0 && "mt-4")}>
            {g.title && <p className="mb-1 px-2.5 text-[10.5px] font-semibold uppercase tracking-[0.08em] text-zinc-400">{g.title}</p>}
            <div className="space-y-px">
              {g.items.map(({ href, label, icon: Icon }) => {
                const active = current?.href === href;
                return (
                  <Link key={href} href={href} onClick={() => setMobileNav(false)}
                    className={cn("group flex items-center gap-2.5 rounded-lg px-2.5 py-[7px] text-[13px] transition-all",
                      active
                        ? "bg-white font-medium text-zinc-900 shadow-[0_1px_2px_rgba(9,9,11,0.06),0_0_0_1px_rgba(9,9,11,0.05)]"
                        : "text-zinc-600 hover:bg-zinc-200/50 hover:text-zinc-900")}>
                    <Icon className={cn("h-4 w-4 transition-colors", active ? "text-indigo-600" : "text-zinc-400 group-hover:text-zinc-600")} />
                    {label}
                  </Link>
                );
              })}
            </div>
          </div>
        ))}
      </div>
      <div className="border-t border-zinc-200/80 p-2.5">
        <div className="flex items-center gap-2.5 rounded-lg px-2 py-2">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-zinc-700 to-zinc-900 text-[11px] font-semibold text-white ring-2 ring-white">
            {initials}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-[12.5px] font-medium text-zinc-900">{me.user.full_name}</p>
            <p className="text-[11px] capitalize text-zinc-500">{me.user.role}</p>
          </div>
          <button onClick={logout} className="rounded-md p-1.5 text-zinc-400 transition-colors hover:bg-zinc-200/60 hover:text-zinc-700" aria-label="Sign out" title="Sign out">
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </div>
    </nav>
  );

  return (
    <SessionContext.Provider value={me}>
      <div className="flex min-h-screen">
        <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 lg:block">{sidebar}</aside>
        {mobileNav && (
          <div className="animate-fade fixed inset-0 z-40 bg-zinc-950/30 lg:hidden" onClick={() => setMobileNav(false)}>
            <aside className="h-full w-64 bg-white" onClick={(e) => e.stopPropagation()}>{sidebar}</aside>
          </div>
        )}
        <div className="flex min-w-0 flex-1 flex-col lg:pl-60">
          <header className="sticky top-0 z-20 flex h-[52px] items-center gap-2.5 border-b border-zinc-200/70 bg-white/75 px-4 backdrop-blur-xl backdrop-saturate-150 lg:px-8">
            <button className="rounded-md p-1 text-zinc-500 hover:bg-zinc-100 lg:hidden" onClick={() => setMobileNav(true)} aria-label="Open navigation"><Menu className="h-5 w-5" /></button>
            <nav aria-label="Breadcrumb" className="hidden items-center gap-1.5 text-[13px] sm:flex">
              <span className="text-zinc-400">{me.workspace.name}</span>
              <ChevronRight className="h-3.5 w-3.5 text-zinc-300" />
              <span className="font-medium text-zinc-900">{current?.label ?? "EstateFlow"}</span>
            </nav>
            <div className="flex-1" />
            <span className={cn("hidden items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11.5px] font-medium md:inline-flex",
              me.ai.live ? "border-emerald-200 bg-emerald-50/70 text-emerald-700" : "border-zinc-200 bg-white text-zinc-600")}>
              <span className={cn("h-1.5 w-1.5 rounded-full", me.ai.live ? "bg-emerald-500 shadow-[0_0_0_3px_rgba(16,185,129,0.15)]" : "bg-zinc-400")} />
              {me.ai.live ? `AI live · ${me.ai.provider}` : "AI · deterministic demo mode"}
            </span>
            <Button variant="outline" size="sm" onClick={() => setDemoOpen(true)}>
              <Compass /> Guided demo
            </Button>
          </header>
          <main className="animate-fade-up mx-auto w-full max-w-[1480px] flex-1 px-4 py-7 lg:px-8">{children}</main>
        </div>
      </div>
      <GuidedDemo open={demoOpen} onClose={() => setDemoOpen(false)} />
    </SessionContext.Provider>
  );
}
