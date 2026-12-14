import { Briefcase, FilePlus2, Filter, RefreshCw } from "lucide-react";
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { JobCard } from "../components/JobBits";
import { Button, EmptyState, Field, Input, Modal, PageHeader, Select, Spinner, Textarea, Toggle } from "../components/ui";
import { useApiMutation, useApiQuery } from "../hooks/useApi";
import { api } from "../services/api";
import type { JobDetail, JobPage, Source } from "../types";

const FILTER_KEYS = ["q", "category", "work_arrangement", "employment_type", "application_method", "match_status", "min_score", "published_within_days", "source", "eligible_only", "sort"] as const;

function ImportDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const navigate = useNavigate();
  const [form, setForm] = useState({ url: "", title: "", company: "", location: "", description: "" });
  const importJob = useApiMutation((body: typeof form) => api.post<JobDetail>("/jobs/import", Object.fromEntries(Object.entries(body).map(([k, v]) => [k, v || null]))), {
    invalidate: [["jobs"], ["stats"]], success: "Job imported and scored.",
    onSuccess: (job) => { onClose(); navigate(`/jobs/${job.id}`); },
  });
  return (
    <Modal open={open} onClose={onClose} title="Import a job manually" wide>
      <p className="mb-4 text-sm text-slate-500">
        Use this for offers from LinkedIn, Indeed, Rekrute and other sites that cannot be collected automatically. Paste the link and,
        if the site does not allow automated reading, paste the description too.
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Offer URL" className="sm:col-span-2"><Input value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} placeholder="https://…" /></Field>
        <Field label="Job title"><Input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field>
        <Field label="Company"><Input value={form.company} onChange={(e) => setForm({ ...form, company: e.target.value })} /></Field>
        <Field label="Location" className="sm:col-span-2"><Input value={form.location} onChange={(e) => setForm({ ...form, location: e.target.value })} placeholder="Casablanca, Remote (EMEA)…" /></Field>
        <Field label="Description" className="sm:col-span-2"><Textarea rows={8} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button loading={importJob.isPending} disabled={!form.url && !form.description} onClick={() => importJob.mutate(form)}>Import</Button>
      </div>
    </Modal>
  );
}

export default function Jobs() {
  const [params, setParams] = useSearchParams();
  const [showFilters, setShowFilters] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const page = Number(params.get("page") ?? 1);
  const query = new URLSearchParams();
  FILTER_KEYS.forEach((k) => { const v = params.get(k); if (v) query.set(k, v); });
  query.set("page", String(page));
  const { data, isLoading, isFetching } = useApiQuery<JobPage>(["jobs", query.toString()], `/jobs?${query}`);
  const { data: sources } = useApiQuery<Source[]>(["sources"], "/sources");
  const discover = useApiMutation(() => api.post<{ mode: string; created?: number }>("/discovery/run"), {
    invalidate: [["jobs"], ["stats"]], success: (r) => (r.mode === "queued" ? "Discovery started in the background." : `${r.created ?? 0} new jobs found.`),
  });

  const set = (key: string, value: string | null) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value); else next.delete(key);
    next.delete("page");
    setParams(next, { replace: true });
  };
  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <>
      <PageHeader title="Jobs" description={data ? `${data.total} offers match your filters` : undefined}
        actions={<>
          <Button variant="secondary" onClick={() => setImportOpen(true)}><FilePlus2 className="h-4 w-4" />Import job</Button>
          <Button onClick={() => discover.mutate(undefined)} loading={discover.isPending}><RefreshCw className="h-4 w-4" />Find new jobs</Button>
        </>} />
      <div className="mb-4 flex flex-wrap gap-2">
        <Input className="max-w-xs" placeholder="Search title, company, description…" defaultValue={params.get("q") ?? ""}
          onKeyDown={(e) => e.key === "Enter" && set("q", e.currentTarget.value.trim() || null)} onBlur={(e) => set("q", e.currentTarget.value.trim() || null)} />
        <Select className="w-auto" value={params.get("category") ?? ""} onChange={(e) => set("category", e.target.value || null)}>
          <option value="">All categories</option><option value="excellent">Excellent (85+)</option><option value="good">Good (70–84)</option><option value="potential">Potential (55–69)</option><option value="low">Low (&lt;55)</option>
        </Select>
        <Select className="w-auto" value={params.get("work_arrangement") ?? ""} onChange={(e) => set("work_arrangement", e.target.value || null)}>
          <option value="">Any arrangement</option><option value="onsite">On-site</option><option value="hybrid">Hybrid</option><option value="remote">Remote</option>
        </Select>
        <Select className="w-auto" value={params.get("sort") ?? "score"} onChange={(e) => set("sort", e.target.value)}>
          <option value="score">Best match</option><option value="published">Most recent</option><option value="discovered">Recently found</option>
        </Select>
        <Button variant="ghost" onClick={() => setShowFilters(!showFilters)}><Filter className="h-4 w-4" />More filters</Button>
      </div>
      {showFilters && (
        <div className="mb-4 grid gap-3 rounded-xl border border-slate-200 bg-white p-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Employment type"><Select value={params.get("employment_type") ?? ""} onChange={(e) => set("employment_type", e.target.value || null)}>
            <option value="">Any</option>{["internship", "full_time", "part_time", "contract", "freelance"].map((t) => <option key={t} value={t}>{t.replace("_", " ")}</option>)}
          </Select></Field>
          <Field label="Application method"><Select value={params.get("application_method") ?? ""} onChange={(e) => set("application_method", e.target.value || null)}>
            <option value="">Any</option><option value="direct_email">Direct e-mail</option><option value="career_portal">Career portal</option><option value="linkedin_easy_apply">LinkedIn Easy Apply</option><option value="external_platform">External platform</option>
          </Select></Field>
          <Field label="Status"><Select value={params.get("match_status") ?? ""} onChange={(e) => set("match_status", e.target.value || null)}>
            <option value="">Any (hide dismissed)</option><option value="new">New</option><option value="saved">Saved</option><option value="applied">Applied</option><option value="dismissed">Dismissed</option>
          </Select></Field>
          <Field label="Source"><Select value={params.get("source") ?? ""} onChange={(e) => set("source", e.target.value || null)}>
            <option value="">All sources</option>{sources?.map((s) => <option key={s.key} value={s.key}>{s.name}</option>)}
          </Select></Field>
          <Field label="Minimum score"><Input type="number" min={0} max={100} value={params.get("min_score") ?? ""} onChange={(e) => set("min_score", e.target.value || null)} /></Field>
          <Field label="Published within (days)"><Input type="number" min={1} value={params.get("published_within_days") ?? ""} onChange={(e) => set("published_within_days", e.target.value || null)} /></Field>
          <div className="sm:col-span-2 flex items-end"><Toggle label="Only offers I am eligible for" checked={params.get("eligible_only") === "true"} onChange={(v) => set("eligible_only", v ? "true" : null)} /></div>
        </div>
      )}
      {isLoading ? <Spinner /> : !data?.items.length ? (
        <EmptyState icon={<Briefcase className="h-8 w-8" />} title="No jobs found">Try removing filters, or click “Find new jobs”. Matching needs an uploaded CV.</EmptyState>
      ) : (
        <div className={isFetching ? "space-y-3 opacity-60 transition" : "space-y-3"}>
          {data.items.map((job) => <JobCard key={job.id} job={job} />)}
        </div>
      )}
      {data && totalPages > 1 && (
        <div className="mt-6 flex items-center justify-center gap-3 text-sm">
          <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => { const n = new URLSearchParams(params); n.set("page", String(page - 1)); setParams(n); }}>Previous</Button>
          <span className="text-slate-500">Page {page} of {totalPages}</span>
          <Button variant="secondary" size="sm" disabled={page >= totalPages} onClick={() => { const n = new URLSearchParams(params); n.set("page", String(page + 1)); setParams(n); }}>Next</Button>
        </div>
      )}
      <ImportDialog open={importOpen} onClose={() => setImportOpen(false)} />
    </>
  );
}
