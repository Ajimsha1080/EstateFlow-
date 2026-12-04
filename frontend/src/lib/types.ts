export type Role = "admin" | "manager" | "agent" | "viewer";

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: Role;
  phone?: string | null;
  is_active: boolean;
  last_login_at?: string | null;
  open_leads?: number;
}

export interface Me {
  user: User;
  workspace: { id: number; name: string; slug: string; is_demo: boolean; timezone: string };
  ai: { provider: string; live: boolean; embedding_model: string };
}

export interface Property {
  id: number;
  reference: string;
  title: string;
  location: string;
  community: string | null;
  property_type: string;
  bedrooms: number;
  bathrooms: number;
  price_aed: number;
  size_sqft: number;
  description: string;
  amenities: string[];
  images: string[];
  status: string;
  listing_type: "sale" | "rent";
  furnished: boolean;
  created_at: string;
  updated_at: string;
}

export interface PropertyCard {
  id: number;
  reference: string;
  title: string;
  location: string;
  community: string | null;
  property_type: string;
  bedrooms: number;
  bathrooms: number;
  price_aed: number;
  size_sqft: number;
  listing_type: "sale" | "rent";
  status: string;
  amenities: string[];
  reasons?: string[];
  match_score?: number;
  similarity?: number;
  exact?: boolean;
}

export interface Lead {
  id: number;
  name: string;
  email: string | null;
  phone: string | null;
  whatsapp_number: string | null;
  budget_min: number | null;
  budget_max: number | null;
  preferred_location: string | null;
  property_type: string | null;
  bedrooms: number | null;
  listing_type: string | null;
  requirements: string | null;
  source: string;
  status: string;
  score: number;
  score_reasons: { points: number; reason: string }[];
  assigned_agent_id: number | null;
  assigned_agent: { id: number; full_name: string; email: string } | null;
  last_contact_at: string | null;
  next_follow_up_at: string | null;
  ai_summary: string | null;
  whatsapp_opt_in: boolean;
  email_opt_in: boolean;
  notes: string | null;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
}

export interface Appointment {
  id: number;
  lead_id: number | null;
  property_id: number | null;
  agent_id: number | null;
  starts_at: string;
  ends_at: string;
  status: string;
  customer_name: string;
  customer_phone: string | null;
  customer_email: string | null;
  notes: string | null;
  confirmation_status: string | null;
  is_demo: boolean;
  property: { id: number; reference: string; title: string; location: string } | null;
  agent: { id: number; full_name: string; email: string } | null;
  lead: { id: number; name: string; status: string } | null;
}

export interface Step {
  id: string;
  name: string;
  status: string;
  detail?: string;
  duration_ms?: number;
  output?: Record<string, unknown>;
  engine?: string;
}

export interface Execution {
  id: number;
  workflow_id: number;
  workflow: string;
  workflow_key: string;
  status: string;
  engine_used: string;
  trigger_event: string;
  triggered_by: string;
  entity_type: string | null;
  entity_id: number | null;
  error: string | null;
  attempt: number;
  retry_of_id: number | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  is_demo: boolean;
  step_summary: { name: string; status: string }[];
  steps?: Step[];
  input?: Record<string, unknown>;
  output?: Record<string, unknown>;
}

export interface Workflow {
  id: number;
  key: string;
  name: string;
  description: string;
  trigger_type: string;
  trigger_event: string;
  enabled: boolean;
  engine: "auto" | "n8n" | "local";
  resolved_engine: string;
  n8n_webhook_path: string | null;
  n8n_webhook_url: string | null;
  steps: { id: string; name: string; action: string }[];
  last_run_at: string | null;
  stats: Record<string, number>;
  entity_type: string | null;
}

export interface Content {
  id: number;
  property_id: number | null;
  property: { id: number; reference: string; title: string; location: string } | null;
  content_type: string;
  platform: string;
  tone: string;
  language: string;
  title: string;
  body: string;
  details: { hashtags?: string[]; seo_title?: string; meta_description?: string; keywords?: string[] };
  status: string;
  provider: string;
  reviewed_at: string | null;
  review_note: string | null;
  workflow_execution_id: number | null;
  is_demo: boolean;
  created_at: string;
}

export interface Paged<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}
