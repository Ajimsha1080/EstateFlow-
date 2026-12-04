"use client";

import * as React from "react";
import { api, useApi } from "@/lib/api";
import type { Appointment, Lead, Paged, Property, User } from "@/lib/types";
import { gstInputToISO, isoToGstInput } from "@/lib/utils";
import { Field, Input, Modal, Select, Switch, Textarea } from "./ui/primitives";
import { Button } from "./ui/button";
import { useToast } from "./ui/toast";

type ApptFormProps = { open: boolean; onClose: () => void; leadId?: number; defaultStart?: string; onSaved: (a: Appointment) => void };

export function AppointmentFormModal(props: ApptFormProps) {
  return props.open ? <AppointmentFormBody {...props} /> : null;
}

function AppointmentFormBody({ open, onClose, leadId, defaultStart, onSaved }: ApptFormProps) {
  const toast = useToast();
  const leads = useApi<Paged<Lead>>(open ? "/leads?page_size=200&sort=name" : null, [open]);
  const props = useApi<Paged<Property>>(open ? "/properties?page_size=100&status=available&sort=newest" : null, [open]);
  const agents = useApi<User[]>(open ? "/users" : null, [open]);
  const [f, setF] = React.useState({ lead_id: leadId?.toString() ?? "", property_id: "", agent_id: "", starts_at: defaultStart ?? "", duration: "60", notes: "", run_automation: true });
  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (defaultStart) return;
    api<{ starts_at: string }>("/appointments/next-slot").then((r) => setF((x) => ({ ...x, starts_at: x.starts_at || isoToGstInput(r.starts_at) }))).catch(() => {});
  }, [defaultStart]);

  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF((x) => ({ ...x, [k]: e.target.value }));

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      const a = await api<Appointment>("/appointments", {
        method: "POST",
        json: {
          lead_id: Number(f.lead_id), property_id: f.property_id ? Number(f.property_id) : null,
          agent_id: f.agent_id ? Number(f.agent_id) : null, starts_at: gstInputToISO(f.starts_at),
          duration_minutes: Number(f.duration), notes: f.notes || null, run_automation: f.run_automation,
        },
      });
      toast({ kind: "success", title: "Viewing booked", description: f.run_automation ? "Appointment automation is confirming and notifying." : undefined });
      onSaved(a);
      onClose();
    } catch (e) { setError((e as Error).message); } finally { setSaving(false); }
  };

  return (
    <Modal open={open} onClose={onClose} title="Book a property viewing" description="Viewings run 09:00–20:00 GST. Agent calendar conflicts are rejected."
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} loading={saving} disabled={!f.lead_id || !f.starts_at}>Book viewing</Button></>}>
      {error && <p className="mb-4 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Lead *" className="sm:col-span-2">
          <Select value={f.lead_id} onChange={set("lead_id")} disabled={!!leadId}>
            <option value="">Select a lead…</option>
            {leads.data?.items.map((l) => <option key={l.id} value={l.id}>{l.name}{l.preferred_location ? ` — ${l.preferred_location}` : ""}</option>)}
          </Select>
        </Field>
        <Field label="Property" className="sm:col-span-2">
          <Select value={f.property_id} onChange={set("property_id")}>
            <option value="">Select a property…</option>
            {props.data?.items.map((p) => <option key={p.id} value={p.id}>{p.reference} — {p.title}</option>)}
          </Select>
        </Field>
        <Field label="Start (GST) *"><Input type="datetime-local" value={f.starts_at} onChange={set("starts_at")} /></Field>
        <Field label="Duration">
          <Select value={f.duration} onChange={set("duration")}><option value="30">30 min</option><option value="60">1 hour</option><option value="90">1.5 hours</option></Select>
        </Field>
        <Field label="Agent" hint="Defaults to the lead's assigned agent" className="sm:col-span-2">
          <Select value={f.agent_id} onChange={set("agent_id")}>
            <option value="">Lead&apos;s assigned agent</option>
            {agents.data?.filter((a) => a.role !== "viewer").map((a) => <option key={a.id} value={a.id}>{a.full_name}</option>)}
          </Select>
        </Field>
        <Field label="Notes" className="sm:col-span-2"><Textarea rows={2} value={f.notes} onChange={set("notes")} /></Field>
        <label className="flex items-center gap-2 text-sm sm:col-span-2">
          <Switch checked={f.run_automation} onChange={(v) => setF((x) => ({ ...x, run_automation: v }))} label="Run appointment automation" />
          Run Appointment Automation (confirm, send confirmation per consent, notify agent)
        </label>
      </div>
    </Modal>
  );
}
