import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function fmtAED(v: number | null | undefined, rent = false): string {
  if (v === null || v === undefined) return "—";
  let s: string;
  if (v >= 1_000_000) s = `AED ${(v / 1_000_000).toFixed(3).replace(/\.?0+$/, "")}M`;
  else if (v >= 1_000) s = `AED ${Math.round(v / 1_000)}K`;
  else s = `AED ${v.toLocaleString()}`;
  return rent ? `${s}/yr` : s;
}

export function fmtNum(v: number | null | undefined) {
  return v === null || v === undefined ? "—" : v.toLocaleString("en-US");
}

const GST: Intl.DateTimeFormatOptions = { timeZone: "Asia/Dubai" };

export function fmtDate(iso: string | null | undefined) {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString("en-GB", { ...GST, day: "numeric", month: "short", year: "numeric" });
}

export function fmtDateTime(iso: string | null | undefined) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("en-GB", {
    ...GST, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
  });
}

export function fmtTime(iso: string) {
  return new Date(iso).toLocaleTimeString("en-GB", { ...GST, hour: "2-digit", minute: "2-digit" });
}

export function timeAgo(iso: string | null | undefined) {
  if (!iso) return "—";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  const fut = s < 0;
  const a = Math.abs(s);
  const r =
    a < 60 ? "just now" : a < 3600 ? `${Math.floor(a / 60)}m` : a < 86400 ? `${Math.floor(a / 3600)}h` : `${Math.floor(a / 86400)}d`;
  if (r === "just now") return r;
  return fut ? `in ${r}` : `${r} ago`;
}

const LABELS: Record<string, string> = {
  whatsapp: "WhatsApp", ai_assistant: "AI Assistant", linkedin: "LinkedIn", walk_in: "Walk-in", no_show: "No-show",
  instagram_caption: "Instagram caption", linkedin_post: "LinkedIn post", facebook_post: "Facebook post", seo_listing: "SEO listing",
  n8n: "n8n", local_simulation: "Local runner", sms: "SMS", seo: "SEO", ai: "AI",
};
export function label(s: string | null | undefined) {
  if (!s) return "—";
  return LABELS[s] ?? s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()).replace(/\bAi\b/g, "AI").replace(/Whatsapp/g, "WhatsApp");
}

export function beds(n: number | null | undefined) {
  if (n === null || n === undefined) return "—";
  return n === 0 ? "Studio" : `${n} BR`;
}

/** Convert a Date-local input value (interpreted as GST) to ISO. */
export function gstInputToISO(value: string) {
  return new Date(`${value}:00+04:00`).toISOString();
}

export function isoToGstInput(iso: string) {
  const d = new Date(new Date(iso).getTime() + 4 * 3600 * 1000);
  return d.toISOString().slice(0, 16);
}
