import { Building2, Clock, Globe2, Mail, MapPin } from "lucide-react";
import { Link } from "react-router-dom";
import { ARRANGEMENT, LANGUAGE, METHOD, SCOPE, STATUS_TONE, label, timeAgo } from "../services/format";
import type { JobSummary } from "../types";
import { Badge, ScoreRing, categoryTone } from "./ui";

export function EligibilityBadge({ job }: { job: Pick<JobSummary, "remote_scope" | "match"> }) {
  if (job.match && !job.match.eligible) return <Badge tone="red" title="Location rules exclude candidates in your country">Not eligible</Badge>;
  if (job.remote_scope === "unknown") return <Badge tone="amber" title="The offer does not say where remote candidates may live">Eligibility unclear</Badge>;
  return <Badge tone="green">{SCOPE[job.remote_scope] ?? "Eligible"}</Badge>;
}

export function JobCard({ job }: { job: JobSummary }) {
  const m = job.match;
  return (
    <Link to={`/jobs/${job.id}`} className="group flex gap-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition hover:border-brand-300 hover:shadow">
      {m ? <ScoreRing score={m.score} category={m.category} /> : <div className="h-[52px] w-[52px] shrink-0 rounded-full bg-slate-100" />}
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <h3 className="truncate font-semibold text-slate-900 group-hover:text-brand-700">{job.title}</h3>
            <p className="flex items-center gap-1.5 text-sm text-slate-600"><Building2 className="h-3.5 w-3.5" />{job.company_name}</p>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {m && <Badge tone={categoryTone[m.category]}>{label(m.category)}</Badge>}
            {job.application_status && <Badge tone={STATUS_TONE[job.application_status] ?? "slate"}>{label(job.application_status)}</Badge>}
            {m?.status === "saved" && <Badge tone="brand">Saved</Badge>}
          </div>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500">
          <span className="flex items-center gap-1"><MapPin className="h-3.5 w-3.5" />{job.location_raw || job.city || job.country || "—"}</span>
          <span className="flex items-center gap-1"><Globe2 className="h-3.5 w-3.5" />{ARRANGEMENT[job.work_arrangement] ?? job.work_arrangement}</span>
          <span>{label(job.employment_type)} · {label(job.seniority)}</span>
          <span>{LANGUAGE[job.language] ?? job.language}</span>
          <span className="flex items-center gap-1"><Mail className="h-3.5 w-3.5" />{job.hr_email ? job.hr_email : METHOD[job.application_method] ?? "—"}</span>
          <span className="flex items-center gap-1"><Clock className="h-3.5 w-3.5" />{timeAgo(job.published_at ?? job.discovered_at)}</span>
        </div>
        {m && <p className="mt-2 line-clamp-2 text-sm text-slate-600">{m.explanation}</p>}
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <EligibilityBadge job={job} />
          {m?.matching_skills.slice(0, 6).map((s) => <Badge key={s} tone="slate">{s}</Badge>)}
          <span className="ml-auto text-xs text-slate-400">via {job.source_name}</span>
        </div>
      </div>
    </Link>
  );
}
