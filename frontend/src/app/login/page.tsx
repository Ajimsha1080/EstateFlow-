"use client";

import * as React from "react";
import { ArrowRight, Bot, MessageCircle, Sparkles, Workflow } from "lucide-react";
import { BrandLogo } from "@/components/brand-logo";
import { api, useQueryParam } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Field, Input, Spinner } from "@/components/ui/primitives";

const DEMO_ACCOUNTS = [
  { email: "layla.haddad@estateflow.demo", role: "Admin" },
  { email: "omar.siddiqui@estateflow.demo", role: "Sales manager" },
  { email: "priya.nair@estateflow.demo", role: "Agent" },
  { email: "daniel.costa@estateflow.demo", role: "Viewer (read-only)" },
];
const DEMO_PASSWORD = "EstateFlow2026!";

/**
 * No sign-in screen for the demo: this route opens the seeded demo workspace straight away.
 * The form below is only shown after signing out (?signin, to switch role) or when the API refuses
 * auto sign-in (production, or DEMO_AUTO_LOGIN=false), so real workspaces still require a password.
 */
export default function LoginPage() {
  const manual = useQueryParam("signin") !== null;
  return manual ? <SignInForm /> : <AutoSignIn />;
}

function AutoSignIn() {
  const [failed, setFailed] = React.useState<string | null>(null);

  React.useEffect(() => {
    // During hydration this component renders before the ?signin flag is read; never auto-sign-in then.
    if (new URLSearchParams(window.location.search).has("signin")) return;
    api("/auth/demo", { method: "POST" })
      // Full navigation so the new session starts from a clean client state.
      .then(() => window.location.replace("/overview"))
      .catch((err) => setFailed(err instanceof Error ? err.message : "Demo sign-in unavailable"));
  }, []);

  if (failed) return <SignInForm notice={`${failed}. Sign in with an account instead.`} />;
  return (
    <div className="flex h-screen flex-col items-center justify-center gap-3 text-[13px] text-zinc-500">
      <Spinner className="h-5 w-5" />
      Opening the EstateFlow demo workspace…
    </div>
  );
}

function SignInForm({ notice }: { notice?: string }) {
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(false);

  const submit = async (e?: React.FormEvent, creds?: { email: string; password: string }) => {
    e?.preventDefault();
    setLoading(true);
    setError(null);
    try {
      await api("/auth/login", { method: "POST", json: creds ?? { email, password } });
      // Full navigation so the new session starts from a clean client state.
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.href = "/overview";
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign in failed");
      setLoading(false);
    }
  };

  return (
    <div className="grid min-h-screen bg-white lg:grid-cols-[1.05fr_1fr]">
      <div className="relative m-2 hidden flex-col justify-between overflow-hidden rounded-[20px] bg-zinc-950 p-12 text-white lg:flex">
        <div className="bg-grid absolute inset-0 [mask-image:radial-gradient(ellipse_at_top_left,black,transparent_70%)]" />
        <div className="absolute -right-40 -top-40 h-[480px] w-[480px] rounded-full bg-indigo-600/30 blur-[120px]" />
        <div className="absolute -bottom-48 left-10 h-[420px] w-[420px] rounded-full bg-violet-600/20 blur-[120px]" />
        <div className="relative flex items-center gap-2.5">
          <BrandLogo size="md" className="shadow-[0_4px_16px_rgba(99,102,241,0.45),inset_0_1px_0_rgba(255,255,255,0.3)]" />
          <span className="text-[17px] font-semibold tracking-[-0.02em]">EstateFlow AI</span>
        </div>
        <div className="relative max-w-lg">
          <span className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-3 py-1 text-[12px] text-zinc-300 backdrop-blur">
            <span className="h-1.5 w-1.5 rounded-full bg-indigo-400" />AI sales &amp; automation for Dubai real estate
          </span>
          <h1 className="mt-5 text-[40px] font-semibold leading-[1.08] tracking-[-0.035em]">
            From first enquiry to signed deal,{" "}
            <span className="bg-gradient-to-r from-indigo-300 via-violet-300 to-fuchsia-300 bg-clip-text text-transparent">on autopilot.</span>
          </h1>
          <p className="mt-4 text-[15px] leading-relaxed text-zinc-400">
            One workspace for AI property matching, lead qualification, WhatsApp engagement, viewings and marketing content.
          </p>
          <ul className="mt-9 grid grid-cols-2 gap-3">
            {[
              [Bot, "Grounded AI assistant", "Answers only from your live listings"],
              [MessageCircle, "WhatsApp Cloud API", "Consent & 24-hour window built in"],
              [Workflow, "n8n automations", "Step-level execution logs & retries"],
              [Sparkles, "EN / AR marketing", "Drafts with an approval workflow"],
            ].map(([Icon, t, d], i) => {
              const I = Icon as typeof Bot;
              return (
                <li key={i} className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-4 backdrop-blur-sm">
                  <I className="h-4 w-4 text-indigo-300" />
                  <p className="mt-3 text-[13px] font-medium text-zinc-100">{t as string}</p>
                  <p className="mt-0.5 text-[12px] text-zinc-500">{d as string}</p>
                </li>
              );
            })}
          </ul>
        </div>
        <p className="relative text-[12px] text-zinc-500">Portfolio demonstration build · all listings and customers are fictional.</p>
      </div>

      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-[380px]">
          <div className="mb-8 flex items-center gap-2.5 lg:hidden">
            <BrandLogo size="sm" />
            <span className="font-semibold">EstateFlow AI</span>
          </div>
          <h2 className="text-[26px] font-semibold tracking-[-0.03em]">Welcome back</h2>
          <p className="mt-1.5 text-[14px] text-zinc-500">Sign in to your EstateFlow workspace.</p>
          {notice && <p className="mt-6 rounded-lg border border-amber-200/80 bg-amber-50/70 px-3 py-2 text-[13px] text-amber-800">{notice}</p>}
          <form onSubmit={submit} className="mt-8 space-y-4">
            <Field label="Email">
              <Input type="email" autoComplete="email" required placeholder="you@agency.ae" className="h-10" value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
            <Field label="Password">
              <Input type="password" autoComplete="current-password" required placeholder="••••••••••" className="h-10" value={password} onChange={(e) => setPassword(e.target.value)} />
            </Field>
            {error && <p className="rounded-lg border border-red-200/80 bg-red-50/70 px-3 py-2 text-[13px] text-red-700">{error}</p>}
            <Button type="submit" size="lg" variant="navy" className="h-10 w-full" loading={loading}>Sign in <ArrowRight /></Button>
          </form>

          <div className="my-8 flex items-center gap-3 text-[11px] font-medium uppercase tracking-[0.08em] text-zinc-400">
            <div className="h-px flex-1 bg-zinc-200" />Or explore the demo<div className="h-px flex-1 bg-zinc-200" />
          </div>

          <div className="rounded-2xl border border-zinc-200/80 bg-zinc-50/60 p-1.5">
            <div className="flex items-center justify-between px-2.5 pb-2 pt-1.5">
              <p className="text-[12px] text-zinc-500">One-click sign in · password <code className="rounded bg-white px-1 py-0.5 font-mono text-[11px] text-zinc-700 ring-1 ring-zinc-200">{DEMO_PASSWORD}</code></p>
              <span className="rounded-md bg-amber-50 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800 ring-1 ring-amber-200">DEMO DATA</span>
            </div>
            <div className="space-y-1">
              {DEMO_ACCOUNTS.map((a) => (
                <button key={a.email} type="button" disabled={loading}
                  onClick={() => submit(undefined, { email: a.email, password: DEMO_PASSWORD })}
                  className="group flex w-full items-center gap-3 rounded-xl border border-zinc-200/80 bg-white px-3 py-2.5 text-left shadow-[0_1px_2px_rgba(9,9,11,0.04)] transition-all hover:border-indigo-200 hover:shadow-[0_2px_8px_-2px_rgba(79,70,229,0.15)] disabled:opacity-60">
                  <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-zinc-100 text-[11px] font-semibold text-zinc-600 group-hover:bg-indigo-50 group-hover:text-indigo-700">
                    {a.email[0].toUpperCase()}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-[13px] font-medium text-zinc-900">{a.role}</span>
                    <span className="block truncate text-[11.5px] text-zinc-500">{a.email}</span>
                  </span>
                  <ArrowRight className="h-4 w-4 text-zinc-300 transition-transform group-hover:translate-x-0.5 group-hover:text-indigo-500" />
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
