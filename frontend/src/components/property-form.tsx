"use client";

import * as React from "react";
import { api } from "@/lib/api";
import type { Property } from "@/lib/types";
import { label } from "@/lib/utils";
import { Field, Input, Modal, Select, Switch, Textarea } from "./ui/primitives";
import { Button } from "./ui/button";
import { useToast } from "./ui/toast";
import { PROPERTY_TYPES } from "./lead-form";

export const PROPERTY_STATUSES = ["available", "reserved", "sold", "rented", "off_market"];

type PropertyFormProps = { open: boolean; onClose: () => void; property?: Property | null; onSaved: (p: Property) => void };

export function PropertyFormModal(props: PropertyFormProps) {
  return props.open ? <PropertyFormBody {...props} /> : null;
}

const BLANK_PROPERTY = { title: "", reference: "", location: "", community: "", property_type: "apartment", bedrooms: "2", bathrooms: "2",
  price_aed: "", size_sqft: "", description: "", amenities: "", images: "", status: "available", listing_type: "sale" as string, furnished: false };

function PropertyFormBody({ open, onClose, property, onSaved }: PropertyFormProps) {
  const toast = useToast();
  const [f, setF] = React.useState(() => (property ? {
      title: property.title, reference: property.reference, location: property.location, community: property.community ?? "",
      property_type: property.property_type, bedrooms: String(property.bedrooms), bathrooms: String(property.bathrooms),
      price_aed: String(property.price_aed), size_sqft: String(property.size_sqft), description: property.description,
      amenities: property.amenities.join(", "), images: property.images.join("\n"), status: property.status,
      listing_type: property.listing_type as string, furnished: property.furnished,
    } : BLANK_PROPERTY));
  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF((x) => ({ ...x, [k]: e.target.value }));

  const save = async () => {
    setSaving(true);
    setError(null);
    const body: Record<string, unknown> = {
      title: f.title.trim(), location: f.location.trim(), community: f.community.trim() || null, property_type: f.property_type,
      bedrooms: Number(f.bedrooms), bathrooms: Number(f.bathrooms), price_aed: Number(f.price_aed), size_sqft: Number(f.size_sqft),
      description: f.description, amenities: f.amenities.split(",").map((s) => s.trim()).filter(Boolean),
      images: f.images.split("\n").map((s) => s.trim()).filter(Boolean), status: f.status, listing_type: f.listing_type, furnished: f.furnished,
    };
    if (!property && f.reference.trim()) body.reference = f.reference.trim();
    try {
      const p = property
        ? await api<Property>(`/properties/${property.id}`, { method: "PATCH", json: body })
        : await api<Property>("/properties", { method: "POST", json: body });
      toast({ kind: "success", title: property ? "Listing updated" : `Listing ${p.reference} created`,
        description: property ? undefined : "Marketing Content Automation drafted copy for review." });
      onSaved(p);
      onClose();
    } catch (e) { setError((e as Error).message); } finally { setSaving(false); }
  };

  return (
    <Modal open={open} onClose={onClose} size="lg" title={property ? `Edit ${property.reference}` : "New listing"}
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} loading={saving}>{property ? "Save changes" : "Create listing"}</Button></>}>
      {error && <p className="mb-4 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Title *" className="sm:col-span-2"><Input value={f.title} onChange={set("title")} placeholder="2 BR Apartment · Marina Crest Residences" /></Field>
        <Field label="Reference" hint={property ? "References cannot be changed" : "Leave blank to auto-generate (EF-AREA-####)"}>
          <Input value={f.reference} onChange={set("reference")} disabled={!!property} /></Field>
        <Field label="Listing type"><Select value={f.listing_type} onChange={set("listing_type")}><option value="sale">For sale</option><option value="rent">For rent (annual)</option></Select></Field>
        <Field label="Location (area) *"><Input value={f.location} onChange={set("location")} placeholder="Dubai Marina" /></Field>
        <Field label="Community / building"><Input value={f.community} onChange={set("community")} /></Field>
        <Field label="Property type"><Select value={f.property_type} onChange={set("property_type")}>{PROPERTY_TYPES.map((t) => <option key={t} value={t}>{label(t)}</option>)}</Select></Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label="Bedrooms (0 = studio)"><Input type="number" min={0} max={20} value={f.bedrooms} onChange={set("bedrooms")} /></Field>
          <Field label="Bathrooms"><Input type="number" min={0} max={20} value={f.bathrooms} onChange={set("bathrooms")} /></Field>
        </div>
        <Field label={f.listing_type === "rent" ? "Annual rent (AED) *" : "Price (AED) *"}><Input type="number" min={1} value={f.price_aed} onChange={set("price_aed")} /></Field>
        <Field label="Size (sq ft) *"><Input type="number" min={1} value={f.size_sqft} onChange={set("size_sqft")} /></Field>
        <Field label="Status"><Select value={f.status} onChange={set("status")}>{PROPERTY_STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}</Select></Field>
        <label className="flex items-center gap-2 self-end pb-2 text-sm"><Switch checked={f.furnished} onChange={(v) => setF((x) => ({ ...x, furnished: v }))} label="Furnished" /> Furnished</label>
        <Field label="Amenities (comma separated)" className="sm:col-span-2"><Input value={f.amenities} onChange={set("amenities")} placeholder="Swimming pool, Gym, Sea view" /></Field>
        <Field label="Description" className="sm:col-span-2" hint="Tip: use 'AI description' on the listing page to draft this from the facts above."><Textarea rows={4} value={f.description} onChange={set("description")} /></Field>
        <Field label="Image URLs (one per line, https://)" className="sm:col-span-2"><Textarea rows={2} value={f.images} onChange={set("images")} /></Field>
      </div>
    </Modal>
  );
}
