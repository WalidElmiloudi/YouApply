export interface User { id: number; email: string; full_name: string; created_at: string }

export interface Skill { name: string; category: string; source: string }
export interface Education { institution: string; degree: string; details?: string; start_year?: number | null; end_year?: number | null; in_progress?: boolean }
export interface Experience { title: string; company: string; description: string; start_year?: number | null; end_year?: number | null; current?: boolean; technologies?: string[] }
export interface Project { name: string; subtitle?: string; description: string; technologies: string[]; url?: string; source?: string }
export interface Certification { name: string; description?: string }
export interface LanguageSkill { language: string; level: string; cefr?: string }

export interface Profile {
  full_name: string; email: string; phone: string; location: string; headline: string; summary: string;
  links: string[]; education: Education[]; experience: Experience[]; projects: Project[];
  certifications: Certification[]; languages: LanguageSkill[]; interests: string[];
  years_experience: number; education_level: number; is_student: boolean; reviewed: boolean;
  extraction_method: string; skills: Skill[]; updated_at: string;
}

export interface CVDocument { id: number; original_filename: string; size_bytes: number; content_type: string; language: string | null; is_primary: boolean; created_at: string }

export interface Preferences {
  keywords: string[]; fields: string[]; seniority_levels: string[]; employment_types: string[];
  work_arrangements: string[]; candidate_country: string; include_local: boolean; local_cities: string[];
  include_worldwide_remote: boolean; include_freelance: boolean; preferred_countries: string[];
  excluded_countries: string[]; excluded_keywords: string[]; excluded_companies: string[];
  application_languages: ("fr" | "en" | "ar")[]; max_job_age_days: number; enabled_sources: string[];
  matching_weights: Record<string, number>;
}

export interface Match {
  id: number; score: number; category: "excellent" | "good" | "potential" | "low";
  breakdown: Record<string, { score: number; weight?: number; points?: number; [k: string]: unknown }>;
  matching_skills: string[]; missing_skills: string[]; relevant_experience: string[]; weaknesses: string[];
  explanation: string; recommendation: string; eligible: boolean; status: string; notes: string;
}

export interface Contact { id: number; email: string; name: string | null; contact_type: string; source_url: string; verification_status: string; retrieved_at: string; opted_out: boolean }

export interface Company {
  id: number; name: string; website: string | null; domain: string | null; industry: string | null;
  description: string | null; summary: string | null; headquarters: string | null; size: string | null;
  linkedin_url: string | null; logo_url: string | null; info_source_url: string | null; researched_at: string | null;
  contacts: Contact[];
}

export interface JobSummary {
  id: number; title: string; company_name: string; company_id: number | null; location_raw: string;
  city: string | null; country: string | null; work_arrangement: string; remote_scope: string;
  employment_type: string; seniority: string; language: string; salary: string | null; url: string;
  apply_url: string | null; application_method: string; published_at: string | null; discovered_at: string;
  source_name: string; source_attribution: string; match: Match | null; application_status: string | null;
  hr_email: string | null;
}

export interface JobDetail extends JobSummary {
  description: string; description_summary: string; eligible_regions: string[]; eligibility_notes: string;
  timezone_requirement: string | null; tags: string[]; analysis: Record<string, unknown>; company: Company | null;
}

export interface JobPage { items: JobSummary[]; total: number; page: number; page_size: number }

export interface Draft { id: number; version: number; subject: string; body: string; language: string; generator: string; created_at: string }
export interface AppEvent { event_type: string; detail: Record<string, unknown>; created_at: string }

export interface Application {
  id: number; job_id: number; job_title: string; company_name: string; job_url: string; match_score: number | null;
  status: string; method: string; recipient_email: string | null; contact_verification: string | null;
  contact_source_url: string | null; language: string; has_cover_letter: boolean; has_tailored_cv: boolean; cv_filename: string | null;
  approved_at: string | null; approved_by: string | null; sent_at: string | null; sending_method: string | null;
  attempts: number; last_error: string | null; follow_up_date: string | null; response_received: string;
  interview_status: string; final_result: string; notes: string; created_at: string;
  draft: Draft | null; drafts: Draft[]; events: AppEvent[];
}

export interface Automation {
  send_mode: "draft" | "approval" | "auto"; auto_send_consent_at: string | null; auto_send_min_score: number;
  auto_send_require_verified_contact: boolean; daily_send_limit: number; company_cooldown_days: number;
  sending_paused: boolean; generate_cover_letters: boolean; tailor_cv: boolean; auto_prepare_min_score: number; discovery_enabled: boolean;
  notification_min_score: number; notification_frequency: "immediate" | "daily"; notification_channels: string[];
  max_daily_notifications: number; notification_categories: string[]; notification_email: string | null;
  telegram_chat_id: string | null; discord_configured: boolean; data_retention_days: number; excel_auto_sync: boolean;
}

export interface LLMSettings { provider: "heuristic" | "anthropic" | "openai_compatible"; model: string | null; base_url: string | null; api_key?: string | null; api_key_set: boolean }
export interface EmailAccount { id: number; provider: string; email_address: string; display_name: string; smtp_host: string | null; smtp_port: number | null; is_default: boolean; status: string; created_at: string }
export interface Notification { id: number; kind: string; channel: string; title: string; body: string; payload: Record<string, unknown>; status: string; error: string | null; read_at: string | null; created_at: string; job_id: number | null; application_id: number | null }
export interface Source { key: string; name: string; kind: string; enabled: boolean; attribution: string; terms_url: string; last_run_at: string | null; last_status: string }

export interface DashboardStats {
  total_jobs: number; new_this_week: number; excellent_matches: number; good_matches: number;
  by_category: Record<string, number>; awaiting_review: number; pending_approval: number; drafts: number;
  applications_sent: number; responses: number; interviews: number; offers: number; response_rate: number;
  interview_rate: number; by_status: Record<string, number>;
  top_matches: { job_id: number; title: string; company: string; score: number; category: string; work_arrangement: string; location: string; discovered_at: string }[];
  timeline: { date: string; discovered: number; applied: number }[]; demo_mode: boolean;
}
