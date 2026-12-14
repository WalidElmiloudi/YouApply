import { ArrowLeft, Bookmark, Building2, ExternalLink, EyeOff, Globe, Linkedin, Mail, Search, Send, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { EligibilityBadge } from "../components/JobBits";
import { Alert, Badge, Button, Card, PageHeader, ScoreRing, Select, Spinner, Textarea, categoryTone } from "../components/ui";
import { useApiMutation, useApiQuery } from "../hooks/useApi";
import { api } from "../services/api";
import { ARRANGEMENT, LANGUAGE, METHOD, SCOPE, fmtDate, label } from "../services/format";
import type { Application, Contact, JobDetail as Job } from "../types";

const COMPONENT_LABEL: Record<string, string> = { skills: "Skills", experience: "Experience & seniority", education: "Education", title: "Title & field", location: "Location & arrangement", languages: "Languages" };

export const VERIFICATION: Record<string, { text: string; tone: "green" | "blue" | "amber" | "red" }> = {
  published_in_offer: { text: "Published in the offer", tone: "green" },
  verified_official: { text: "Official company website", tone: "green" },
  domain_mismatch: { text: "Domain differs from company", tone: "amber" },
  unverified: { text: "Unverified", tone: "amber" },
};

function ContactRow({ contact }: { contact: Contact }) {
  const v = VERIFICATION[contact.verification_status] ?? { text: label(contact.verification_status), tone: "amber" as const };
  return (
    <li className="flex flex-wrap items-center gap-2 py-2 text-sm">
      <Mail className="h-4 w-4 text-slate-400" />
      <span className="font-medium text-slate-800">{contact.email}</span>
      <Badge tone="slate">{label(contact.contact_type)}</Badge>
      <Badge tone={v.tone}>{v.text}</Badge>
      {contact.opted_out && <Badge tone="red">Opted out</Badge>}
      <a href={contact.source_url} target="_blank" rel="noreferrer" className="ml-auto text-xs text-brand-700 hover:underline">Source</a>
    </li>
  );
}

export default function JobDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { data: job, isLoading } = useApiQuery<Job>(["job", id], `/jobs/${id}`);
  const { data: apps } = useApiQuery<Application[]>(["applications"], "/applications");
  const [language, setLanguage] = useState("");
  const [notes, setNotes] = useState<string | null>(null);
  const application = apps?.find((a) => a.job_id === Number(id));

  const updateMatch = useApiMutation((body: { status?: string; notes?: string }) => api.patch(`/jobs/${id}/match`, body), { invalidate: [["job", id], ["jobs"], ["stats"]], success: "Saved." });
  const research = useApiMutation(() => api.post<Job>(`/jobs/${id}/research`), { invalidate: [["job", id], ["companies"]], success: "Company research updated." });
  const prepare = useApiMutation(() => api.post<Application>("/applications", { job_id: Number(id), language: language || null }), {
    invalidate: [["applications"], ["stats"], ["job", id]], success: "Application draft prepared. Review it before sending.",
    onSuccess: (a) => navigate(`/applications?open=${a.id}`),
  });

  if (isLoading || !job) return <Spinner />;
  const m = job.match;
  const contacts = (job.company?.contacts ?? []).filter((c) => c.verification_status !== "domain_mismatch");
  const flagged = (job.company?.contacts ?? []).filter((c) => c.verification_status === "domain_mismatch");

  return (
    <>
      <button onClick={() => navigate(-1)} className="mb-3 flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="h-4 w-4" />Back</button>
      <PageHeader title={job.title}
        description={<span className="flex flex-wrap items-center gap-2"><Building2 className="h-4 w-4" />{job.company_name} · {job.location_raw || "—"} · {ARRANGEMENT[job.work_arrangement]}</span>}
        actions={<>
          <Button variant="secondary" onClick={() => updateMatch.mutate({ status: m?.status === "saved" ? "new" : "saved" })}><Bookmark className="h-4 w-4" />{m?.status === "saved" ? "Unsave" : "Save"}</Button>
          <Button variant="secondary" onClick={() => updateMatch.mutate({ status: "dismissed" })}><EyeOff className="h-4 w-4" />Dismiss</Button>
          <a href={job.url} target="_blank" rel="noreferrer"><Button variant="secondary"><ExternalLink className="h-4 w-4" />Original offer</Button></a>
        </>} />

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          {m && (
            <Card title="Why this score">
              <div className="flex flex-wrap items-start gap-5">
                <ScoreRing score={m.score} category={m.category} size={84} />
                <div className="min-w-0 flex-1 space-y-2">
                  <div className="flex flex-wrap gap-2"><Badge tone={categoryTone[m.category]}>{label(m.category)} match</Badge><EligibilityBadge job={job} /></div>
                  <p className="text-sm text-slate-700">{m.explanation}</p>
                  <p className="text-sm font-medium text-slate-900">{m.recommendation}</p>
                </div>
              </div>
              <div className="mt-5 grid gap-3 sm:grid-cols-2">
                {Object.entries(m.breakdown).filter(([k]) => COMPONENT_LABEL[k]).map(([key, comp]) => (
                  <div key={key}>
                    <div className="mb-1 flex justify-between text-xs"><span className="text-slate-600">{COMPONENT_LABEL[key]} <span className="text-slate-400">({comp.weight}%)</span></span><span className="font-medium text-slate-800">{Math.round(comp.score * 100)}%</span></div>
                    <div className="h-1.5 rounded-full bg-slate-100"><div className="h-1.5 rounded-full bg-brand-500" style={{ width: `${comp.score * 100}%` }} /></div>
                  </div>
                ))}
              </div>
              <div className="mt-5 grid gap-4 sm:grid-cols-2 text-sm">
                <div><p className="mb-1.5 text-xs font-medium text-slate-500">Matching skills</p><div className="flex flex-wrap gap-1.5">{m.matching_skills.length ? m.matching_skills.map((s) => <Badge key={s} tone="green">{s}</Badge>) : <span className="text-slate-400">—</span>}</div></div>
                <div><p className="mb-1.5 text-xs font-medium text-slate-500">Missing skills</p><div className="flex flex-wrap gap-1.5">{m.missing_skills.length ? m.missing_skills.map((s) => <Badge key={s} tone="amber">{s}</Badge>) : <span className="text-slate-400">None</span>}</div></div>
                {m.relevant_experience.length > 0 && <div className="sm:col-span-2"><p className="mb-1 text-xs font-medium text-slate-500">Relevant experience & projects</p><ul className="list-inside list-disc text-slate-700">{m.relevant_experience.map((e) => <li key={e}>{e}</li>)}</ul></div>}
                {m.weaknesses.length > 0 && <div className="sm:col-span-2"><p className="mb-1 text-xs font-medium text-slate-500">Points to watch</p><ul className="list-inside list-disc text-slate-700">{m.weaknesses.map((e) => <li key={e}>{e}</li>)}</ul></div>}
              </div>
            </Card>
          )}
          <Card title="Job description">
            <dl className="mb-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
              {[["Type", label(job.employment_type)], ["Level", label(job.seniority)], ["Language", LANGUAGE[job.language] ?? job.language], ["Published", fmtDate(job.published_at)], ["Remote scope", SCOPE[job.remote_scope]], ["Salary", job.salary || "Not stated"], ["Time zone", job.timezone_requirement || "—"], ["Source", job.source_name]].map(([k, v]) => (
                <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd className="font-medium text-slate-800">{v}</dd></div>
              ))}
            </dl>
            {job.eligibility_notes && <div className="mb-4"><Alert tone={m?.eligible === false ? "red" : "blue"}>{job.eligibility_notes}</Alert></div>}
            <div className="prose-pre max-h-[32rem] overflow-y-auto text-sm leading-relaxed text-slate-700">{job.description}</div>
            {job.source_attribution && <p className="mt-4 border-t border-slate-100 pt-3 text-xs text-slate-400">{job.source_attribution} — <a className="underline" href={job.url} target="_blank" rel="noreferrer">view the original posting</a></p>}
          </Card>
        </div>

        <div className="space-y-6">
          <Card title="Apply">
            {application ? (
              <div className="space-y-3 text-sm">
                <p>Application status: <Badge tone="brand">{label(application.status)}</Badge></p>
                <Link to={`/applications?open=${application.id}`}><Button className="w-full"><Send className="h-4 w-4" />Open application</Button></Link>
              </div>
            ) : (
              <div className="space-y-3 text-sm">
                <p className="text-slate-600">Method: <strong>{METHOD[job.application_method]}</strong></p>
                {job.application_method === "direct_email" ? (
                  <>
                    <Select value={language} onChange={(e) => setLanguage(e.target.value)}>
                      <option value="">Language: automatic</option><option value="fr">Français</option><option value="en">English</option><option value="ar">العربية</option>
                    </Select>
                    <Button className="w-full" onClick={() => prepare.mutate(undefined)} loading={prepare.isPending}><Mail className="h-4 w-4" />Prepare application</Button>
                    <p className="text-xs text-slate-500">A draft is generated from your CV for you to review. Nothing is sent without your approval.</p>
                  </>
                ) : (
                  <>
                    <a href={job.apply_url || job.url} target="_blank" rel="noreferrer"><Button className="w-full"><ExternalLink className="h-4 w-4" />Apply on the website</Button></a>
                    <Button variant="secondary" className="w-full" onClick={() => prepare.mutate(undefined)} loading={prepare.isPending}>Prepare tailored CV + cover letter</Button>
                  </>
                )}
              </div>
            )}
          </Card>
          <Card title="Company" action={<Button size="sm" variant="ghost" onClick={() => research.mutate(undefined)} loading={research.isPending}><Search className="h-3.5 w-3.5" />Research</Button>}>
            {job.company ? (
              <div className="space-y-3 text-sm">
                <p className="font-medium text-slate-900">{job.company.name}</p>
                {job.company.summary ? <p className="text-slate-600">{job.company.summary}</p> : <p className="text-slate-400">No public company information found yet.</p>}
                <div className="flex flex-wrap gap-3 text-xs">
                  {job.company.website && <a href={job.company.website} target="_blank" rel="noreferrer" className="flex items-center gap-1 text-brand-700 hover:underline"><Globe className="h-3.5 w-3.5" />Website</a>}
                  {job.company.linkedin_url && <a href={job.company.linkedin_url} target="_blank" rel="noreferrer" className="flex items-center gap-1 text-brand-700 hover:underline"><Linkedin className="h-3.5 w-3.5" />LinkedIn</a>}
                  {job.company.info_source_url && <a href={job.company.info_source_url} target="_blank" rel="noreferrer" className="text-slate-500 hover:underline">Info source</a>}
                </div>
                <div className="border-t border-slate-100 pt-3">
                  <p className="mb-1 flex items-center gap-1 text-xs font-medium text-slate-500"><ShieldCheck className="h-3.5 w-3.5" />HR contacts (public, with source)</p>
                  {contacts.length ? <ul className="divide-y divide-slate-100">{contacts.map((c) => <ContactRow key={c.id} contact={c} />)}</ul> : <p className="text-slate-400">Not found</p>}
                  {flagged.length > 0 && <p className="mt-2 text-xs text-amber-700">{flagged.length} address(es) in the offer use another domain and are not used automatically.</p>}
                </div>
              </div>
            ) : <p className="text-sm text-slate-400">Unknown company.</p>}
          </Card>
          <Card title="Notes">
            <Textarea rows={4} value={notes ?? m?.notes ?? ""} onChange={(e) => setNotes(e.target.value)} placeholder="Private notes about this offer…" />
            <Button size="sm" className="mt-2" variant="secondary" disabled={notes === null} onClick={() => updateMatch.mutate({ notes: notes ?? "" })}>Save notes</Button>
          </Card>
        </div>
      </div>
    </>
  );
}
