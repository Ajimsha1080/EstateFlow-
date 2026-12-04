"use client";

import * as React from "react";
import Link from "next/link";
import { api, ApiError, useApi } from "@/lib/api";
import type { Lead, User } from "@/lib/types";
import { gstInputToISO, isoToGstInput, label } from "@/lib/utils";
import { Field, Input, Modal, Select, Switch, Textarea } from "./ui/primitives";
import { Button } from "./ui/button";
import { useToast } from "./ui/toast";

export const LEAD_STATUSES = ["new", "contacted", "qualified", "viewing_scheduled", "negotiation", "converted", "lost"];
export const LEAD_SOURCES = ["website", "whatsapp", "ai_assistant", "property_portal", "referral", "walk_in", "instagram",
  "facebook", "linkedin", "csv_import", "other"];
export const PROPERTY_TYPES = ["apartment", "villa", "townhouse", "penthouse", "duplex", "office"];

type Dup = { id: number; name: string; email: string | null; phone: string | null; status: string };

export function useAgents() {
  return useApi<User[]>("/users");
}

type LeadFormProps = { open: boolean; onClose: () => void; lead?: Lead | null; onSaved: (l: Lead) => void };

/** Body mounts only while open, so form state initialises from props and resets on every open. */
export function LeadFormModal(props: LeadFormProps) {
  return props.open ? <LeadFormBody {...props} /> : null;
}

const BLANK_LEAD = {
  name: "", email: "", phone: "", whatsapp_number: "", budget_min: "", budget_max: "", preferred_location: "",
  property_type: "", bedrooms: "", listing_type: "", requirements: "", source: "website", status: "new",
  assigned_agent_id: "", next_follow_up_at: "", whatsapp_opt_in: false, email_opt_in: false, notes: "",
};

function initialLead(lead?: Lead | null): typeof BLANK_LEAD {
  if (!lead) return BLANK_LEAD;
  return {
        name: lead.name, email: lead.email ?? "", phone: lead.phone ?? "", whatsapp_number: lead.whatsapp_number ?? "",
        budget_min: lead.budget_min?.toString() ?? "", budget_max: lead.budget_max?.toString() ?? "",
        preferred_location: lead.preferred_location ?? "", property_type: lead.property_type ?? "",
        bedrooms: lead.bedrooms?.toString() ?? "", listing_type: lead.listing_type ?? "", requirements: lead.requirements ?? "",
        source: lead.source, status: lead.status, assigned_agent_id: lead.assigned_agent_id?.toString() ?? "",
        next_follow_up_at: lead.next_follow_up_at ? isoToGstInput(lead.next_follow_up_at) : "",
        whatsapp_opt_in: lead.whatsapp_opt_in, email_opt_in: lead.email_opt_in, notes: lead.notes ?? "",
  };
}

function LeadFormBody({ open, onClose, lead, onSaved }: LeadFormProps) {
  const toast = useToast();
  const agents = useAgents();
  const [f, setF] = React.useState(() => initialLead(lead));
  const [saving, setSaving] = React.useState(false);
  const [dups, setDups] = React.useState<Dup[] | null>(null);
  const [errors, setErrors] = React.useState<string | null>(null);

  const set = (k: keyof typeof BLANK_LEAD) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setF((x) => ({ ...x, [k]: e.target.value }));

  const save = async (allowDuplicate = false) => {
    setSaving(true);
    setErrors(null);
    const num = (v: string) => (v === "" ? null : Number(v));
    const str = (v: string) => (v.trim() === "" ? null : v.trim());
    const body = {
      name: f.name.trim(), email: str(f.email), phone: str(f.phone), whatsapp_number: str(f.whatsapp_number),
      budget_min: num(f.budget_min), budget_max: num(f.budget_max), preferred_location: str(f.preferred_location),
      property_type: str(f.property_type), bedrooms: num(f.bedrooms), listing_type: str(f.listing_type),
      requirements: str(f.requirements), source: f.source, status: f.status, assigned_agent_id: num(f.assigned_agent_id),
      next_follow_up_at: f.next_follow_up_at ? gstInputToISO(f.next_follow_up_at) : null,
      whatsapp_opt_in: f.whatsapp_opt_in, email_opt_in: f.email_opt_in, notes: str(f.notes),
    };
    try {
      const saved = lead
        ? await api<Lead>(`/leads/${lead.id}`, { method: "PATCH", json: body })
        : await api<Lead>(`/leads${allowDuplicate ? "?allow_duplicate=true" : ""}`, { method: "POST", json: body });
      toast({ kind: "success", title: lead ? "Lead updated" : "Lead created",
        description: `Score ${saved.score}/100 · ${label(saved.status)}${!lead ? " — new-lead automation triggered" : ""}` });
      onSaved(saved);
      onClose();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        const d = (e.data as { detail: { duplicates: Dup[] } }).detail;
        setDups(d.duplicates);
      } else setErrors((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} size="lg" title={lead ? `Edit ${lead.name}` : "New lead"}
      description="Phone numbers are normalised to international format for duplicate detection."
      footer={<>
        <Button variant="outline" onClick={onClose}>Cancel</Button>
        {dups && <Button variant="outline" onClick={() => save(true)} loading={saving}>Create anyway</Button>}
        <Button onClick={() => save(false)} loading={saving} disabled={f.name.trim().length < 2}>{lead ? "Save changes" : "Create lead"}</Button>
      </>}>
      {dups && (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm">
          <p className="font-medium text-amber-900">Possible duplicate{dups.length > 1 ? "s" : ""} found</p>
          {dups.map((d) => (
            <p key={d.id} className="text-xs text-amber-900">
              <Link className="underline" href={`/leads/${d.id}`}>{d.name}</Link> · {d.email ?? "no email"} · {d.phone ?? "no phone"} · {label(d.status)}
            </p>
          ))}
        </div>
      )}
      {errors && <p className="mb-4 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{errors}</p>}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Full name *"><Input value={f.name} onChange={set("name")} required /></Field>
        <Field label="Email"><Input type="email" value={f.email} onChange={set("email")} /></Field>
        <Field label="Phone"><Input value={f.phone} onChange={set("phone")} placeholder="+971 50 555 0000" /></Field>
        <Field label="WhatsApp number"><Input value={f.whatsapp_number} onChange={set("whatsapp_number")} placeholder="+971 50 555 0000" /></Field>
        <Field label="Budget min (AED)"><Input type="number" min={0} value={f.budget_min} onChange={set("budget_min")} /></Field>
        <Field label="Budget max (AED)"><Input type="number" min={0} value={f.budget_max} onChange={set("budget_max")} /></Field>
        <Field label="Preferred location"><Input value={f.preferred_location} onChange={set("preferred_location")} placeholder="Dubai Marina" /></Field>
        <div className="grid grid-cols-3 gap-2">
          <Field label="Type"><Select value={f.property_type} onChange={set("property_type")}><option value="">Any</option>{PROPERTY_TYPES.map((t) => <option key={t} value={t}>{label(t)}</option>)}</Select></Field>
          <Field label="Beds"><Input type="number" min={0} max={20} value={f.bedrooms} onChange={set("bedrooms")} /></Field>
          <Field label="Buy/Rent"><Select value={f.listing_type} onChange={set("listing_type")}><option value="">—</option><option value="sale">Buy</option><option value="rent">Rent</option></Select></Field>
        </div>
        <Field label="Requirements" className="sm:col-span-2"><Textarea value={f.requirements} onChange={set("requirements")} rows={2} /></Field>
        <Field label="Source"><Select value={f.source} onChange={set("source")}>{LEAD_SOURCES.map((s) => <option key={s} value={s}>{label(s)}</option>)}</Select></Field>
        <Field label="Status"><Select value={f.status} onChange={set("status")}>{LEAD_STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}</Select></Field>
        <Field label="Assigned agent" hint={!lead ? "Leave empty to let the New Lead automation assign by workload." : undefined}>
          <Select value={f.assigned_agent_id} onChange={set("assigned_agent_id")}>
            <option value="">Unassigned</option>
            {agents.data?.filter((a) => a.role !== "viewer" && a.is_active).map((a) => <option key={a.id} value={a.id}>{a.full_name}</option>)}
          </Select>
        </Field>
        <Field label="Next follow-up (GST)"><Input type="datetime-local" value={f.next_follow_up_at} onChange={set("next_follow_up_at")} /></Field>
        <div className="flex items-center gap-6 sm:col-span-2">
          <label className="flex items-center gap-2 text-sm"><Switch checked={f.whatsapp_opt_in} onChange={(v) => setF((x) => ({ ...x, whatsapp_opt_in: v }))} label="WhatsApp consent" /> WhatsApp consent recorded</label>
          <label className="flex items-center gap-2 text-sm"><Switch checked={f.email_opt_in} onChange={(v) => setF((x) => ({ ...x, email_opt_in: v }))} label="Email consent" /> Email consent recorded</label>
        </div>
        <Field label="Notes" className="sm:col-span-2"><Textarea value={f.notes} onChange={set("notes")} rows={2} /></Field>
      </div>
    </Modal>
  );
}
