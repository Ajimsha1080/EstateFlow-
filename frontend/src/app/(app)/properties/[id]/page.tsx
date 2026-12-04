"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, Bath, BedDouble, Check, Megaphone, Pencil, Ruler, Sofa, Sparkles, Trash2 } from "lucide-react";
import { api, useApi } from "@/lib/api";
import type { Content, Property, PropertyCard } from "@/lib/types";
import { beds, fmtAED, fmtDate, label } from "@/lib/utils";
import { Badge, Card, CardContent, CardHeader, CardTitle, ErrorState, Field, Select, Skeleton } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { PropertyMiniCard, PropertyThumb, StatusBadge } from "@/components/shared";
import { PropertyFormModal } from "@/components/property-form";
import { useSession } from "@/components/session";

export default function PropertyDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const toast = useToast();
  const { can } = useSession();
  const { data: p, error, loading, reload } = useApi<Property>(`/properties/${id}`);
  const similar = useApi<PropertyCard[]>(`/properties/${id}/similar`);
  const content = useApi<Content[]>(`/marketing/content?property_id=${id}`);
  const [editOpen, setEditOpen] = React.useState(false);
  const [tone, setTone] = React.useState("professional");
  const [lang, setLang] = React.useState("en");
  const [draft, setDraft] = React.useState<{ description: string; provider: string } | null>(null);
  const [busy, setBusy] = React.useState<string | null>(null);

  if (error) return <ErrorState message={error} onRetry={() => reload()} />;
  if (loading || !p) return <div className="space-y-4"><Skeleton className="h-10 w-64" /><Skeleton className="h-80 rounded-xl" /></div>;

  const generate = async () => {
    setBusy("gen");
    try {
      const r = await api<{ description: string; provider: string }>(`/properties/${p.id}/ai-description`, {
        method: "POST", json: { tone, language: lang, apply: false },
      });
      setDraft(r);
      content.reload(true);
    } catch (e) { toast({ kind: "error", title: "Generation failed", description: (e as Error).message }); }
    finally { setBusy(null); }
  };

  const applyDraft = async () => {
    if (!draft) return;
    setBusy("apply");
    try {
      await api(`/properties/${p.id}`, { method: "PATCH", json: { description: draft.description } });
      toast({ kind: "success", title: "Description updated on listing" });
      setDraft(null);
      reload(true);
    } catch (e) { toast({ kind: "error", title: "Could not update listing", description: (e as Error).message }); }
    finally { setBusy(null); }
  };

  const remove = async () => {
    if (!confirm(`Delete ${p.reference}? This cannot be undone.`)) return;
    try { await api(`/properties/${p.id}`, { method: "DELETE" }); toast({ kind: "success", title: "Listing deleted" }); router.push("/properties"); }
    catch (e) { toast({ kind: "error", title: "Delete failed", description: (e as Error).message }); }
  };

  return (
    <>
      <Link href="/properties" className="mb-3 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"><ArrowLeft className="h-3 w-3" /> All listings</Link>
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card className="overflow-hidden">
            <PropertyThumb type={p.property_type} image={p.images[0]} className="h-56 w-full" />
            <div className="p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs text-muted-foreground">{p.reference}</span>
                    <StatusBadge status={p.status} />
                    <Badge tone="blue">{p.listing_type === "rent" ? "For rent" : "For sale"}</Badge>
                  </div>
                  <h1 className="mt-1 text-xl font-semibold">{p.title}</h1>
                  <p className="text-sm text-muted-foreground">{p.community ? `${p.community}, ` : ""}{p.location}, Dubai</p>
                </div>
                <div className="text-right">
                  <p className="text-2xl font-semibold">{fmtAED(p.price_aed, p.listing_type === "rent")}</p>
                  <p className="text-xs text-muted-foreground">AED {Math.round(p.price_aed / p.size_sqft).toLocaleString()}/sqft{p.listing_type === "rent" ? " per year" : ""}</p>
                </div>
              </div>
              <div className="mt-4 flex flex-wrap gap-5 text-sm">
                <span className="flex items-center gap-1.5"><BedDouble className="h-4 w-4 text-slate-400" />{beds(p.bedrooms)}</span>
                <span className="flex items-center gap-1.5"><Bath className="h-4 w-4 text-slate-400" />{p.bathrooms} bath</span>
                <span className="flex items-center gap-1.5"><Ruler className="h-4 w-4 text-slate-400" />{p.size_sqft.toLocaleString()} sqft</span>
                <span className="flex items-center gap-1.5"><Sofa className="h-4 w-4 text-slate-400" />{p.furnished ? "Furnished" : "Unfurnished"}</span>
                <span className="text-muted-foreground">{label(p.property_type)} · listed {fmtDate(p.created_at)}</span>
              </div>
              <p className="mt-4 whitespace-pre-wrap text-sm leading-relaxed text-slate-700">{p.description || "No description yet."}</p>
              <div className="mt-4 flex flex-wrap gap-1.5">{p.amenities.map((a) => <Badge key={a}>{a}</Badge>)}</div>
              {can("agent") && (
                <div className="mt-5 flex gap-2 border-t pt-4">
                  <Button size="sm" variant="outline" onClick={() => setEditOpen(true)}><Pencil /> Edit</Button>
                  <Button size="sm" variant="outline" asChild><Link href={`/marketing?property=${p.id}`}><Megaphone /> Marketing content</Link></Button>
                  {can("manager") && <Button size="sm" variant="outline" className="ml-auto text-red-700" onClick={remove}><Trash2 /> Delete</Button>}
                </div>
              )}
            </div>
          </Card>

          {can("agent") && (
            <Card>
              <CardHeader className="pb-2"><CardTitle className="flex items-center gap-2"><Sparkles className="h-4 w-4 text-violet-600" />AI description generator</CardTitle></CardHeader>
              <CardContent>
                <p className="mb-3 text-xs text-muted-foreground">Written only from this listing&apos;s recorded facts. Review before applying.</p>
                <div className="flex flex-wrap items-end gap-2">
                  <Field label="Tone"><Select value={tone} onChange={(e) => setTone(e.target.value)}>{["professional", "luxury", "friendly", "investor"].map((t) => <option key={t} value={t}>{label(t)}</option>)}</Select></Field>
                  <Field label="Language"><Select value={lang} onChange={(e) => setLang(e.target.value)}><option value="en">English</option><option value="ar">Arabic</option></Select></Field>
                  <Button onClick={generate} loading={busy === "gen"}><Sparkles /> Generate draft</Button>
                </div>
                {draft && (
                  <div className="mt-4 rounded-lg border bg-slate-50 p-3">
                    <p dir={lang === "ar" ? "rtl" : "ltr"} className="whitespace-pre-wrap text-sm">{draft.description}</p>
                    <div className="mt-3 flex items-center gap-2">
                      <Badge tone="slate">{draft.provider === "mock" ? "Deterministic demo template" : `Generated by ${draft.provider}`}</Badge>
                      <Button size="sm" className="ml-auto" onClick={applyDraft} loading={busy === "apply"}><Check /> Replace listing description</Button>
                    </div>
                    <p className="mt-2 text-[11px] text-muted-foreground">The draft is also saved in Marketing Studio for review.</p>
                  </div>
                )}
              </CardContent>
            </Card>
          )}
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-2"><CardTitle>Similar properties</CardTitle></CardHeader>
            <CardContent className="space-y-2">
              {similar.loading && <Skeleton className="h-40" />}
              {similar.data?.map((s) => (
                <PropertyMiniCard key={s.id} p={s}><p className="mt-1 text-[11px] text-muted-foreground">{s.reasons?.join(" · ")}</p></PropertyMiniCard>
              ))}
              <p className="text-[11px] text-muted-foreground">Ranked by embedding similarity, price proximity, area and bedrooms.</p>
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2"><CardTitle>Marketing content</CardTitle><Link href={`/marketing?property=${p.id}`} className="text-xs text-primary hover:underline">Open studio</Link></CardHeader>
            <CardContent className="space-y-1.5">
              {content.data?.length === 0 && <p className="text-xs text-muted-foreground">No content yet.</p>}
              {content.data?.slice(0, 8).map((c) => (
                <div key={c.id} className="flex items-center justify-between gap-2 text-xs">
                  <span className="truncate">{label(c.content_type)} · {c.language.toUpperCase()}</span><StatusBadge status={c.status} />
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      </div>
      <PropertyFormModal open={editOpen} onClose={() => setEditOpen(false)} property={p} onSaved={() => { reload(true); similar.reload(true); }} />
    </>
  );
}
