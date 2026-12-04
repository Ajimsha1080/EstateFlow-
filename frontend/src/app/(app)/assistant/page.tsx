"use client";

import * as React from "react";
import Link from "next/link";
import {
  ArrowRight, Bot, BookOpen, CalendarCheck, CheckCircle2, CircleDashed, Lightbulb, MessageSquarePlus, Send, ShieldCheck,
  Sparkles, User, Wrench,
} from "lucide-react";
import { api, useApi } from "@/lib/api";
import type { PropertyCard } from "@/lib/types";
import { cn, fmtAED, label, timeAgo } from "@/lib/utils";
import { Badge, Card, CardContent, CardHeader, CardTitle, Input } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { PropertyMiniCard, StatusBadge } from "@/components/shared";
import { useSession } from "@/components/session";

interface TurnResult {
  conversation_id?: number;
  reply?: string;
  intent: string;
  requirements: Record<string, unknown>;
  missing_fields: string[];
  recommendations: PropertyCard[];
  relaxed_search: boolean;
  knowledge_sources: { title: string; similarity: number }[];
  lead: { id: number; name: string; status: string; score: number; created: boolean; assigned_agent: string | null } | null;
  appointment: { id: number; starts_at: string; property: string; status: string } | null;
  actions: { tool: string; result: unknown }[];
  next_action: string;
  provider: string;
  handoff: boolean;
}
interface Msg { id: number | string; sender: string; body: string; payload?: Partial<TurnResult> }

const PROMPTS = [
  "I need a 2-bedroom apartment in Dubai Marina with a budget of AED 2 million.",
  "Looking to rent a studio in JVC, max 60k per year",
  "3 bed villa in Dubai Hills, budget around 6M, need a garden",
  "What fees do I pay when buying a property in Dubai?",
];
const REQ_LABELS: Record<string, string> = {
  location: "Location", property_type: "Property type", bedrooms: "Bedrooms", budget_min: "Budget min",
  budget_max: "Budget max", listing_type: "Buy / rent", amenities: "Must-haves", name: "Name", email: "Email", phone: "Phone",
};

function fmtReq(k: string, v: unknown) {
  if (v === null || v === undefined) return "—";
  if (k.startsWith("budget")) return fmtAED(v as number);
  if (k === "bedrooms") return v === 0 ? "Studio" : String(v);
  if (k === "listing_type") return v === "rent" ? "Rent" : "Buy";
  if (Array.isArray(v)) return v.join(", ");
  return String(v);
}

export default function AssistantPage() {
  const { can } = useSession();
  const toast = useToast();
  const history = useApi<{ id: number; customer_name: string | null; preview: string; last_message_at: string; is_demo: boolean; lead_id: number | null }[]>("/assistant/conversations");
  const [convId, setConvId] = React.useState<number | null>(null);
  const [messages, setMessages] = React.useState<Msg[]>([]);
  const [last, setLast] = React.useState<TurnResult | null>(null);
  const [text, setText] = React.useState("");
  const [sending, setSending] = React.useState(false);
  const endRef = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [messages, sending]);

  const openConversation = async (id: number) => {
    const c = await api<{ id: number; messages: { id: number; sender: string; body: string; payload: Partial<TurnResult> }[] }>(`/assistant/conversations/${id}`);
    setConvId(id);
    setMessages(c.messages.map((m) => ({ id: m.id, sender: m.sender, body: m.body, payload: m.payload })));
    const lastAi = [...c.messages].reverse().find((m) => m.sender === "ai");
    setLast((lastAi?.payload as TurnResult) ?? null);
  };

  const newChat = () => { setConvId(null); setMessages([]); setLast(null); };

  const send = async (msg?: string) => {
    const body = (msg ?? text).trim();
    if (!body || sending) return;
    setText("");
    setMessages((m) => [...m, { id: `u${Date.now()}`, sender: "customer", body }]);
    setSending(true);
    try {
      const r = await api<TurnResult & { conversation_id: number; message_id: number; reply: string }>("/assistant/chat", {
        method: "POST", json: { message: body, conversation_id: convId },
      });
      setConvId(r.conversation_id);
      setMessages((m) => [...m, { id: r.message_id, sender: "ai", body: r.reply, payload: r }]);
      setLast(r);
      if (r.lead?.created) toast({ kind: "success", title: `Lead created: ${r.lead.name}`, description: `Score ${r.lead.score}/100 · ${label(r.lead.status)}` });
      if (r.appointment) toast({ kind: "success", title: `Viewing requested for ${r.appointment.property}` });
      history.reload(true);
    } catch (e) {
      setMessages((m) => [...m, { id: `e${Date.now()}`, sender: "system", body: (e as Error).message }]);
    } finally {
      setSending(false);
    }
  };

  const req = Object.entries(last?.requirements ?? {}).filter(([k]) => k in REQ_LABELS);

  return (
    <div className="grid h-[calc(100vh-7.5rem)] gap-4 lg:grid-cols-[240px_1fr_340px]">
      {/* history */}
      <Card className="hidden flex-col overflow-hidden lg:flex">
        <div className="flex items-center justify-between border-b px-4 py-3">
          <p className="text-sm font-semibold">Conversations</p>
          <Button size="icon" variant="ghost" onClick={newChat} aria-label="New conversation" title="New conversation"><MessageSquarePlus /></Button>
        </div>
        <div className="flex-1 space-y-0.5 overflow-y-auto p-2 scrollbar-thin">
          {history.data?.length === 0 && <p className="p-3 text-xs text-muted-foreground">No conversations yet.</p>}
          {history.data?.map((c) => (
            <button key={c.id} onClick={() => openConversation(c.id)}
              className={cn("w-full rounded-lg px-3 py-2 text-left hover:bg-muted", convId === c.id && "bg-blue-50")}>
              <div className="flex items-center justify-between gap-2">
                <span className="truncate text-xs font-medium">{c.customer_name ?? "Website visitor"}</span>
                <span className="shrink-0 text-[10px] text-muted-foreground">{timeAgo(c.last_message_at)}</span>
              </div>
              <p className="truncate text-[11px] text-muted-foreground">{c.preview}</p>
            </button>
          ))}
        </div>
      </Card>

      {/* chat */}
      <Card className="flex min-h-0 flex-col overflow-hidden">
        <div className="flex items-center gap-3 border-b px-5 py-3">
          <div className="flex h-8 w-8 items-center justify-center rounded-full bg-violet-100 text-violet-700"><Bot className="h-4 w-4" /></div>
          <div className="flex-1">
            <p className="text-sm font-semibold">EstateFlow AI Assistant</p>
            <p className="text-[11px] text-muted-foreground">Answers only from your live listings and knowledge base · type as the customer</p>
          </div>
          <Button size="sm" variant="outline" onClick={newChat} className="lg:hidden">New</Button>
        </div>
        <div className="flex-1 space-y-4 overflow-y-auto bg-slate-50/60 px-5 py-5 scrollbar-thin">
          {messages.length === 0 && (
            <div className="mx-auto max-w-lg py-8 text-center">
              <Sparkles className="mx-auto h-8 w-8 text-violet-500" />
              <p className="mt-3 font-semibold">Try a customer enquiry</p>
              <p className="mt-1 text-sm text-muted-foreground">The assistant extracts requirements, searches the property database, explains matches and captures the lead.</p>
              <div className="mt-5 grid gap-2">
                {PROMPTS.map((p) => (
                  <button key={p} onClick={() => send(p)} disabled={!can("agent")}
                    className="rounded-lg border bg-white px-4 py-2.5 text-left text-sm hover:border-blue-300 hover:bg-blue-50/40 disabled:opacity-50">
                    {p}
                  </button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m) => (
            <div key={m.id} className={cn("flex gap-3", m.sender === "customer" && "flex-row-reverse")}>
              <div className={cn("flex h-7 w-7 shrink-0 items-center justify-center rounded-full",
                m.sender === "customer" ? "bg-navy text-white" : m.sender === "system" ? "bg-red-100 text-red-700" : "bg-violet-100 text-violet-700")}>
                {m.sender === "customer" ? <User className="h-3.5 w-3.5" /> : <Bot className="h-3.5 w-3.5" />}
              </div>
              <div className={cn("max-w-[85%] space-y-2", m.sender === "customer" && "items-end")}>
                <div className={cn("whitespace-pre-wrap rounded-2xl px-4 py-2.5 text-sm leading-relaxed",
                  m.sender === "customer" ? "rounded-tr-sm bg-navy text-white" : m.sender === "system" ? "bg-red-50 text-red-800" : "rounded-tl-sm border bg-white")}>
                  {m.body}
                </div>
                {m.payload?.recommendations && m.payload.recommendations.length > 0 && (
                  <div className="grid gap-2">
                    {m.payload.relaxed_search && <Badge tone="amber">No exact match — showing closest alternatives</Badge>}
                    {m.payload.recommendations.map((p) => (
                      <PropertyMiniCard key={p.id} p={p}>
                        <ul className="mt-2 space-y-0.5">
                          {(p.reasons ?? []).map((r, i) => (
                            <li key={i} className="flex gap-1.5 text-[11px] text-slate-600"><CheckCircle2 className="mt-0.5 h-3 w-3 shrink-0 text-emerald-600" />{r}</li>
                          ))}
                        </ul>
                      </PropertyMiniCard>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
          {sending && (
            <div className="flex gap-3">
              <div className="flex h-7 w-7 items-center justify-center rounded-full bg-violet-100 text-violet-700"><Bot className="h-3.5 w-3.5" /></div>
              <div className="flex gap-1 rounded-2xl border bg-white px-4 py-3">
                <span className="typing-dot h-1.5 w-1.5 rounded-full bg-slate-400" /><span className="typing-dot h-1.5 w-1.5 rounded-full bg-slate-400" /><span className="typing-dot h-1.5 w-1.5 rounded-full bg-slate-400" />
              </div>
            </div>
          )}
          <div ref={endRef} />
        </div>
        <form onSubmit={(e) => { e.preventDefault(); send(); }} className="flex gap-2 border-t bg-white p-3">
          <Input value={text} onChange={(e) => setText(e.target.value)} maxLength={2000} disabled={!can("agent")}
            placeholder={can("agent") ? "Type a customer message…" : "Viewer role is read-only"} aria-label="Message" />
          <Button type="submit" loading={sending} disabled={!text.trim()}><Send /> Send</Button>
        </form>
      </Card>

      {/* reasoning panel */}
      <div className="hidden min-h-0 space-y-3 overflow-y-auto scrollbar-thin lg:block">
        {!last ? (
          <Card className="p-5 text-sm text-muted-foreground">
            <p className="font-medium text-foreground">AI understanding</p>
            <p className="mt-1 text-xs">After each message this panel shows the structured requirements the model extracted, the tools it ran against the database and the suggested next sales action.</p>
          </Card>
        ) : (
          <>
            <Card>
              <CardHeader className="pb-2"><CardTitle className="flex items-center gap-2"><Sparkles className="h-4 w-4 text-violet-600" />Understood requirements</CardTitle>
                <Badge tone="violet">{label(last.intent)}</Badge></CardHeader>
              <CardContent>
                <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
                  {req.map(([k, v]) => (
                    <div key={k}><dt className="text-muted-foreground">{REQ_LABELS[k]}</dt><dd className="font-medium">{fmtReq(k, v)}</dd></div>
                  ))}
                </dl>
                {req.length === 0 && <p className="text-xs text-muted-foreground">Nothing extracted yet.</p>}
                {last.missing_fields.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-1">
                    <span className="text-[11px] text-muted-foreground">Still needed:</span>
                    {last.missing_fields.map((f) => <Badge key={f} tone="amber"><CircleDashed className="h-3 w-3" />{label(f)}</Badge>)}
                  </div>
                )}
              </CardContent>
            </Card>

            {last.lead && (
              <Card className="border-emerald-200">
                <CardHeader className="pb-2"><CardTitle>CRM lead {last.lead.created ? "created" : "updated"}</CardTitle><StatusBadge status={last.lead.status} /></CardHeader>
                <CardContent className="text-xs">
                  <p className="font-medium">{last.lead.name}</p>
                  <p className="text-muted-foreground">Score {last.lead.score}/100 · Assigned to {last.lead.assigned_agent ?? "—"}</p>
                  <Link href={`/leads/${last.lead.id}`} className="mt-2 inline-flex items-center gap-1 text-primary hover:underline">Open in CRM <ArrowRight className="h-3 w-3" /></Link>
                </CardContent>
              </Card>
            )}
            {last.appointment && (
              <Card>
                <CardHeader className="pb-2"><CardTitle className="flex items-center gap-2"><CalendarCheck className="h-4 w-4" />Viewing</CardTitle><StatusBadge status={last.appointment.status} /></CardHeader>
                <CardContent className="text-xs">
                  {last.appointment.property} · {new Date(last.appointment.starts_at).toLocaleString("en-GB", { timeZone: "Asia/Dubai", dateStyle: "medium", timeStyle: "short" })} GST
                  <Link href="/appointments" className="mt-1 block text-primary hover:underline">Open calendar</Link>
                </CardContent>
              </Card>
            )}

            <Card>
              <CardHeader className="pb-2"><CardTitle className="flex items-center gap-2"><Lightbulb className="h-4 w-4 text-amber-500" />Next sales action</CardTitle></CardHeader>
              <CardContent className="text-sm">{last.next_action}</CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2"><CardTitle className="flex items-center gap-2"><Wrench className="h-4 w-4" />Tool calls</CardTitle>
                <Badge tone={last.provider === "mock" ? "slate" : "green"}>{last.provider === "mock" ? "Deterministic demo" : last.provider}</Badge></CardHeader>
              <CardContent className="space-y-2">
                {last.actions.map((a, i) => (
                  <details key={i} className="rounded-lg border bg-slate-50/60 px-3 py-2">
                    <summary className="cursor-pointer font-mono text-xs font-medium">{a.tool}()</summary>
                    <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap text-[10px] text-slate-600 scrollbar-thin">{JSON.stringify(a.result, null, 2)}</pre>
                  </details>
                ))}
                {last.knowledge_sources.length > 0 && (
                  <div className="text-xs">
                    <p className="flex items-center gap-1 font-medium"><BookOpen className="h-3 w-3" />Knowledge retrieved (RAG)</p>
                    {last.knowledge_sources.map((k) => <p key={k.title} className="text-muted-foreground">{k.title} · sim {k.similarity}</p>)}
                  </div>
                )}
                <p className="flex items-start gap-1.5 pt-1 text-[11px] text-muted-foreground">
                  <ShieldCheck className="mt-0.5 h-3 w-3 shrink-0 text-emerald-600" />
                  Property facts come from database rows; replies citing unretrieved references are rejected.
                </p>
              </CardContent>
            </Card>
          </>
        )}
      </div>
    </div>
  );
}
