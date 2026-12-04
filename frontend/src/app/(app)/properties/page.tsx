"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Bath, BedDouble, Building2, Plus, Ruler, Search } from "lucide-react";
import { useApi } from "@/lib/api";
import type { Paged, Property } from "@/lib/types";
import { beds, fmtAED, label } from "@/lib/utils";
import { Card, EmptyState, ErrorState, Input, PageHeader, Select, Skeleton } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { PropertyThumb, StatusBadge } from "@/components/shared";
import { PROPERTY_STATUSES, PropertyFormModal } from "@/components/property-form";
import { PROPERTY_TYPES } from "@/components/lead-form";
import { useSession } from "@/components/session";

export default function PropertiesPage() {
  const { can } = useSession();
  const router = useRouter();
  const locations = useApi<{ location: string; count: number }[]>("/properties/locations");
  const [q, setQ] = React.useState("");
  const [dq, setDq] = React.useState("");
  const [filters, setFilters] = React.useState({ location: "", property_type: "", bedrooms: "", min_price: "", max_price: "", status: "", listing_type: "", sort: "newest" });
  const [page, setPage] = React.useState(1);
  const [formOpen, setFormOpen] = React.useState(false);
  React.useEffect(() => { const t = setTimeout(() => setDq(q), 300); return () => clearTimeout(t); }, [q]);

  const params = new URLSearchParams({ page: String(page), page_size: "24" });
  if (dq) params.set("q", dq);
  Object.entries(filters).forEach(([k, v]) => v && params.set(k, v));
  const { data, error, loading, reload } = useApi<Paged<Property>>(`/properties?${params}`);
  const setF = (k: keyof typeof filters) => (e: React.ChangeEvent<HTMLSelectElement | HTMLInputElement>) => {
    setFilters((f) => ({ ...f, [k]: e.target.value }));
    setPage(1);
  };
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <>
      <PageHeader title="Property Management" description="Listings inventory — the single source of truth the AI assistant searches."
        actions={can("agent") && <Button size="sm" onClick={() => setFormOpen(true)}><Plus /> New listing</Button>} />

      <Card className="mb-4 p-3">
        <div className="grid grid-cols-2 gap-2 md:grid-cols-4 xl:grid-cols-[minmax(220px,2fr)_repeat(7,minmax(118px,1fr))]">
          <div className="relative col-span-2 md:col-span-4 xl:col-span-1">
            <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
            <Input className="pl-8" placeholder="Search title, reference, area…" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} aria-label="Search properties" />
          </div>
          <Select value={filters.location} onChange={setF("location")} aria-label="Location"><option value="">All areas</option>{locations.data?.map((l) => <option key={l.location} value={l.location}>{l.location} ({l.count})</option>)}</Select>
          <Select value={filters.property_type} onChange={setF("property_type")} aria-label="Type"><option value="">All types</option>{PROPERTY_TYPES.map((t) => <option key={t} value={t}>{label(t)}</option>)}</Select>
          <Select value={filters.bedrooms} onChange={setF("bedrooms")} aria-label="Bedrooms"><option value="">Any beds</option><option value="0">Studio</option>{[1, 2, 3, 4, 5, 6].map((b) => <option key={b} value={b}>{b} BR</option>)}</Select>
          <Select value={filters.listing_type} onChange={setF("listing_type")} aria-label="Listing type"><option value="">Sale/rent</option><option value="sale">For sale</option><option value="rent">For rent</option></Select>
          <Select value={filters.status} onChange={setF("status")} aria-label="Status"><option value="">Status</option>{PROPERTY_STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}</Select>
          <Input type="number" placeholder="Max AED" value={filters.max_price} onChange={setF("max_price")} aria-label="Max price" />
          <Select value={filters.sort} onChange={setF("sort")} aria-label="Sort">
            <option value="newest">Newest</option><option value="price_asc">Price ↑</option><option value="price_desc">Price ↓</option><option value="size_desc">Largest</option><option value="beds_desc">Most beds</option>
          </Select>
        </div>
      </Card>

      {error ? <ErrorState message={error} onRetry={() => reload()} /> : loading && !data ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-64 rounded-xl" />)}</div>
      ) : data!.items.length === 0 ? (
        <EmptyState icon={Building2} title="No listings match" description="Adjust the filters or add a new listing." />
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {data!.items.map((p) => (
              <Link key={p.id} href={`/properties/${p.id}`} className="group overflow-hidden rounded-xl border border-zinc-200/80 bg-white shadow-card transition-all duration-200 hover:-translate-y-0.5 hover:border-zinc-300 hover:shadow-[0_8px_24px_-8px_rgba(9,9,11,0.15)]">
                <div className="relative">
                  <PropertyThumb type={p.property_type} image={p.images[0]} className="h-36 w-full" reference={p.reference} />
                  <div className="absolute right-2 top-2 flex gap-1"><StatusBadge status={p.status} /></div>
                  <span className="absolute left-2 top-2 rounded-md bg-white/90 px-1.5 py-0.5 text-[11px] font-medium text-zinc-700 shadow-sm ring-1 ring-zinc-200/70 backdrop-blur">{p.listing_type === "rent" ? "For rent" : "For sale"}</span>
                </div>
                <div className="p-3">
                  <p className="text-[15px] font-semibold tracking-[-0.01em] tabular-nums">{fmtAED(p.price_aed, p.listing_type === "rent")}</p>
                  <p className="truncate text-sm group-hover:text-primary">{p.title}</p>
                  <p className="truncate text-xs text-muted-foreground">{p.community ? `${p.community}, ` : ""}{p.location}</p>
                  <div className="mt-2 flex gap-3 text-xs text-muted-foreground">
                    <span className="flex items-center gap-1"><BedDouble className="h-3.5 w-3.5" />{beds(p.bedrooms)}</span>
                    <span className="flex items-center gap-1"><Bath className="h-3.5 w-3.5" />{p.bathrooms}</span>
                    <span className="flex items-center gap-1"><Ruler className="h-3.5 w-3.5" />{p.size_sqft.toLocaleString()} sqft</span>
                  </div>
                </div>
              </Link>
            ))}
          </div>
          <div className="mt-4 flex items-center justify-between text-xs text-muted-foreground">
            <span>{data!.total} listings</span>
            <div className="flex items-center gap-2">
              <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
              <span>Page {page} of {pages}</span>
              <Button size="sm" variant="outline" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
            </div>
          </div>
        </>
      )}
      <PropertyFormModal open={formOpen} onClose={() => setFormOpen(false)} onSaved={(p) => router.push(`/properties/${p.id}`)} />
    </>
  );
}
