export const fmtDate = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }) : "—";

export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "—";
  const seconds = (Date.now() - new Date(iso).getTime()) / 1000;
  if (seconds < 60) return "just now";
  const units: [number, string][] = [[86400 * 30, "mo"], [86400, "d"], [3600, "h"], [60, "min"]];
  for (const [size, label] of units) if (seconds >= size) return `${Math.floor(seconds / size)} ${label} ago`;
  return "just now";
}

export const label = (value: string | null | undefined) =>
  value ? value.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase()) : "—";

export const ARRANGEMENT: Record<string, string> = { onsite: "On-site", hybrid: "Hybrid", remote: "Remote", unknown: "Not specified" };
export const SCOPE: Record<string, string> = { worldwide: "Worldwide remote", region: "Regional remote", country: "Country-restricted", morocco: "Morocco", onsite: "On-site abroad", unknown: "Eligibility unclear" };
export const METHOD: Record<string, string> = { direct_email: "Direct e-mail", career_portal: "Career portal", linkedin_easy_apply: "LinkedIn Easy Apply", external_platform: "External platform", contact_form: "Contact form", other: "Other" };
export const LANGUAGE: Record<string, string> = { fr: "Français", en: "English", ar: "العربية" };
export const STATUS_TONE: Record<string, "slate" | "brand" | "green" | "blue" | "amber" | "red" | "violet"> = {
  draft: "slate", pending_approval: "amber", approved: "blue", sending: "blue", sent: "green", failed: "red",
  cancelled: "slate", applied_externally: "violet",
};
