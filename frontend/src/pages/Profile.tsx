import { Download, FileUp, Github, Plus, RefreshCw, Star, Trash2 } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Alert, Badge, Button, Card, Field, Input, PageHeader, Select, Spinner, Tabs, TagInput, Textarea, Toggle } from "../components/ui";
import { useApiMutation, useApiQuery } from "../hooks/useApi";
import { api, download } from "../services/api";
import { fmtDate } from "../services/format";
import type { CVDocument, Education, Experience, LanguageSkill, Preferences, Profile as ProfileT, Project } from "../types";

const CEFR = ["native", "C2", "C1", "B2", "B1", "A2", "A1"];
const EDUCATION_LEVELS = [[0, "No degree / Bac"], [2, "Bac+2"], [3, "Bac+3 (Licence / Bachelor)"], [5, "Bac+5 (Master / Ingénieur)"], [8, "Doctorate"]] as const;

function CVUpload() {
  const input = useRef<HTMLInputElement>(null);
  const client = useQueryClient();
  const { data: cvs } = useApiQuery<CVDocument[]>(["cvs"], "/profile/cvs");
  // Write the fresh profile straight into the cache so the editor never shows (or saves) pre-upload data.
  const fresh = (profile: ProfileT) => client.setQueryData(["profile"], profile);
  // Cancel any in-flight profile fetch first: a stale response must not overwrite the freshly parsed profile.
  const upload = useApiMutation(async (file: File) => { await client.cancelQueries({ queryKey: ["profile"] }); const fd = new FormData(); fd.append("file", file); return api.post<ProfileT>("/profile/cv", fd); }, {
    invalidate: [["cvs"], ["jobs"], ["stats"]], success: "CV analysed. Review the extracted profile below.", onSuccess: fresh,
  });
  const reparse = useApiMutation(async () => { await client.cancelQueries({ queryKey: ["profile"] }); return api.post<ProfileT>("/profile/reparse"); }, { success: "CV re-analysed.", onSuccess: fresh });
  const primary = useApiMutation((id: number) => api.post(`/profile/cvs/${id}/primary`), { invalidate: [["cvs"], ["profile"]], success: "Primary CV changed." });

  return (
    <Card title="Your CV" action={cvs?.length ? <Button size="sm" variant="ghost" onClick={() => reparse.mutate(undefined)} loading={reparse.isPending}><RefreshCw className="h-3.5 w-3.5" />Re-analyse</Button> : undefined}>
      <div className="flex flex-col items-center justify-center gap-3 rounded-lg border-2 border-dashed border-slate-300 px-4 py-8 text-center transition hover:border-brand-400"
        onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) upload.mutate(f); }}>
        <FileUp className="h-8 w-8 text-slate-400" />
        <p className="text-sm text-slate-600">Drop your CV here (PDF or DOCX, max 8 MB)</p>
        <input ref={input} type="file" accept=".pdf,.docx" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); e.target.value = ""; }} />
        <Button onClick={() => input.current?.click()} loading={upload.isPending}>Choose file</Button>
        <p className="text-xs text-slate-400">Your CV is stored privately and only attached to applications you approve.</p>
      </div>
      {!!cvs?.length && (
        <ul className="mt-4 divide-y divide-slate-100 text-sm">
          {cvs.map((cv) => (
            <li key={cv.id} className="flex items-center gap-2 py-2">
              <span className="min-w-0 flex-1 truncate">{cv.original_filename}</span>
              {cv.is_primary ? <Badge tone="green">Primary</Badge> : <Button size="sm" variant="ghost" onClick={() => primary.mutate(cv.id)}><Star className="h-3.5 w-3.5" />Use</Button>}
              <span className="text-xs text-slate-400">{fmtDate(cv.created_at)}</span>
              <button className="text-slate-400 hover:text-brand-700" aria-label="Download" onClick={() => download(`/profile/cvs/${cv.id}/download`, cv.original_filename)}><Download className="h-4 w-4" /></button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

type Repo = { name: string; url: string; description: string; technologies: string[]; topics: string[]; stars: number; pushed_at: string | null; already_in_profile: boolean; matches_project: string | null; readme_skills: string[] };

function GitHubImport() {
  const client = useQueryClient();
  const { data: suggestion } = useApiQuery<{ username: string | null }>(["github-suggestion"], "/profile/github");
  const [username, setUsername] = useState("");
  const [repos, setRepos] = useState<Repo[] | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [addSkills, setAddSkills] = useState(true);
  const [owner, setOwner] = useState(false);
  const user = username || suggestion?.username || "";
  const preview = useApiMutation((u: string) => api.post<{ repositories: Repo[] }>("/profile/github/preview", { username: u }), {
    onSuccess: (r) => { setRepos(r.repositories); setSelected(r.repositories.filter((x) => !x.already_in_profile && (x.matches_project || x.description)).slice(0, 8).map((x) => x.name)); },
  });
  const importRepos = useApiMutation(async () => {
    await client.cancelQueries({ queryKey: ["profile"] });
    return api.post<ProfileT>("/profile/github/import", { username: user, repositories: selected, add_skills: addSkills, confirm_owner: owner });
  }, { success: "Projects imported. Review them in your profile, then save.", invalidate: [["jobs"], ["stats"]], onSuccess: (p) => { client.setQueryData(["profile"], p); setRepos(null); } });
  const toggle = (name: string) => setSelected((s) => (s.includes(name) ? s.filter((x) => x !== name) : [...s, name]));

  return (
    <Card title="Projects from GitHub">
      <p className="mb-3 text-sm text-slate-600">Reads your <strong>public, non-fork</strong> repositories (name, description, languages, topics, README). You choose what to add.</p>
      <div className="flex gap-2">
        <Input value={user} onChange={(e) => setUsername(e.target.value)} placeholder="GitHub username" />
        <Button onClick={() => user && preview.mutate(user)} loading={preview.isPending} disabled={!user}><Github className="h-4 w-4" />Scan</Button>
      </div>
      {repos && (
        <div className="mt-4 space-y-2">
          {repos.length === 0 && <Alert>No public repositories of your own were found.</Alert>}
          {repos.map((r) => (
            <label key={r.name} className={"flex cursor-pointer gap-2 rounded-lg border p-2.5 text-sm " + (selected.includes(r.name) ? "border-brand-400 bg-brand-50" : "border-slate-200")}>
              <input type="checkbox" className="mt-1" disabled={r.already_in_profile} checked={selected.includes(r.name)} onChange={() => toggle(r.name)} />
              <div className="min-w-0">
                <div className="font-medium text-slate-900">{r.name} {r.already_in_profile ? <Badge tone="green">linked</Badge> : r.matches_project && <Badge tone="amber" title="Importing adds this link and its technologies to that CV project instead of a duplicate">= CV project “{r.matches_project}”</Badge>} {r.stars > 0 && <span className="text-xs text-slate-500">★ {r.stars}</span>}</div>
                {r.description && <p className="text-slate-600">{r.description}</p>}
                {r.technologies.length > 0 && <div className="mt-1 flex flex-wrap gap-1">{r.technologies.map((t) => <Badge key={t} tone="blue">{t}</Badge>)}</div>}
                {r.readme_skills.length > 0 && <p className="mt-1 text-xs text-slate-500">Mentioned in README (not added as skills): {r.readme_skills.join(", ")}</p>}
                {!r.description && !r.matches_project && <p className="mt-1 text-xs text-amber-700">No description on GitHub. Add one in your profile after importing.</p>}
              </div>
            </label>
          ))}
          {repos.length > 0 && <>
            <Toggle label="Add their languages and topics to my skills" description="Only what GitHub reports as used in the code. README mentions are not added." checked={addSkills} onChange={setAddSkills} />
            <label className="flex items-start gap-2 text-sm text-slate-700"><input type="checkbox" className="mt-1" checked={owner} onChange={(e) => setOwner(e.target.checked)} />I confirm this GitHub account is mine and these projects are my own work.</label>
            <Button className="w-full" onClick={() => importRepos.mutate(undefined)} loading={importRepos.isPending} disabled={!owner || selected.length === 0}>Import {selected.length} project{selected.length === 1 ? "" : "s"}</Button>
          </>}
        </div>
      )}
    </Card>
  );
}

function ListEditor<T extends object>({ items, onChange, empty, render, blank, addLabel }: { items: T[]; onChange: (v: T[]) => void; empty: string; blank: T; addLabel: string; render: (item: T, set: (patch: Partial<T>) => void) => JSX.Element }) {
  return (
    <div className="space-y-3">
      {items.length === 0 && <p className="text-sm text-slate-400">{empty}</p>}
      {items.map((item, i) => (
        <div key={i} className="relative rounded-lg border border-slate-200 p-3 pr-10">
          {render(item, (patch) => onChange(items.map((x, j) => (j === i ? { ...x, ...patch } : x))))}
          <button className="absolute right-2 top-2 rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600" aria-label="Remove" onClick={() => onChange(items.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></button>
        </div>
      ))}
      <Button size="sm" variant="secondary" onClick={() => onChange([...items, blank])}><Plus className="h-3.5 w-3.5" />{addLabel}</Button>
    </div>
  );
}

function ProfileEditor({ profile, syncing }: { profile: ProfileT; syncing: boolean }) {
  const client = useQueryClient();
  const [p, setP] = useState<ProfileT>(profile);
  const set = (patch: Partial<ProfileT>) => setP((x) => ({ ...x, ...patch }));
  const save = useApiMutation(async (reviewed: boolean) => { await client.cancelQueries({ queryKey: ["profile"] }); return api.put<ProfileT>("/profile", { ...p, skills: p.skills.map((s) => s.name), reviewed: reviewed || p.reviewed }); }, {
    invalidate: [["jobs"], ["stats"]], success: "Profile saved. Matches are being updated.", onSuccess: (r) => client.setQueryData(["profile"], r),
  });
  const dirty = JSON.stringify(p) !== JSON.stringify(profile);

  return (
    <div className="space-y-6">
      {!profile.reviewed && <Alert tone="amber">Check every section: this information was extracted automatically ({profile.extraction_method}). Applications only use what is here, so remove anything wrong and add anything missing.</Alert>}
      <Card title="Identity">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Full name"><Input value={p.full_name} onChange={(e) => set({ full_name: e.target.value })} /></Field>
          <Field label="Headline"><Input value={p.headline} onChange={(e) => set({ headline: e.target.value })} /></Field>
          <Field label="E-mail"><Input value={p.email} onChange={(e) => set({ email: e.target.value })} /></Field>
          <Field label="Phone"><Input value={p.phone} onChange={(e) => set({ phone: e.target.value })} /></Field>
          <Field label="Location"><Input value={p.location} onChange={(e) => set({ location: e.target.value })} /></Field>
          <Field label="Links"><TagInput values={p.links} onChange={(links) => set({ links })} placeholder="github.com/…" /></Field>
          <Field label="Summary" className="sm:col-span-2"><Textarea rows={3} value={p.summary} onChange={(e) => set({ summary: e.target.value })} /></Field>
          <Field label="Highest education level"><Select value={p.education_level} onChange={(e) => set({ education_level: Number(e.target.value) })}>
            {[...new Set([...EDUCATION_LEVELS.map(([v]) => v), p.education_level])].sort((a, b) => a - b).map((v) => <option key={v} value={v}>{EDUCATION_LEVELS.find(([x]) => x === v)?.[1] ?? `Bac+${v}`}</option>)}
          </Select></Field>
          <Field label="Years of professional experience"><Input type="number" min={0} step={0.5} value={p.years_experience} onChange={(e) => set({ years_experience: Number(e.target.value) })} /></Field>
          <div className="sm:col-span-2"><Toggle label="I am currently a student" checked={p.is_student} onChange={(is_student) => set({ is_student })} /></div>
        </div>
      </Card>
      <Card title={`Skills (${p.skills.length})`}>
        <TagInput values={p.skills.map((s) => s.name)} onChange={(names) => set({ skills: names.map((name) => p.skills.find((s) => s.name === name) ?? { name, category: "other", source: "user" }) })} placeholder="Add a skill and press Enter" />
        <p className="mt-2 text-xs text-slate-500">Only list skills you can honestly discuss in an interview.</p>
      </Card>
      <Card title="Education">
        <ListEditor<Education> items={p.education} onChange={(education) => set({ education })} empty="No education entries." addLabel="Add education" blank={{ institution: "", degree: "", in_progress: false }}
          render={(e, s) => <div className="grid gap-2 sm:grid-cols-2">
            <Input placeholder="Degree" value={e.degree} onChange={(x) => s({ degree: x.target.value })} />
            <Input placeholder="Institution" value={e.institution} onChange={(x) => s({ institution: x.target.value })} />
            <Input placeholder="Start year" type="number" value={e.start_year ?? ""} onChange={(x) => s({ start_year: x.target.value ? Number(x.target.value) : null })} />
            <Input placeholder="End year" type="number" value={e.end_year ?? ""} onChange={(x) => s({ end_year: x.target.value ? Number(x.target.value) : null })} />
            <div className="sm:col-span-2"><Toggle label="In progress" checked={!!e.in_progress} onChange={(in_progress) => s({ in_progress })} /></div>
          </div>} />
      </Card>
      <Card title="Experience">
        <ListEditor<Experience> items={p.experience} onChange={(experience) => set({ experience })} empty="No professional experience listed." addLabel="Add experience" blank={{ title: "", company: "", description: "" }}
          render={(e, s) => <div className="grid gap-2 sm:grid-cols-2">
            <Input placeholder="Role" value={e.title} onChange={(x) => s({ title: x.target.value })} />
            <Input placeholder="Organisation" value={e.company} onChange={(x) => s({ company: x.target.value })} />
            <Input placeholder="Start year" type="number" value={e.start_year ?? ""} onChange={(x) => s({ start_year: x.target.value ? Number(x.target.value) : null })} />
            <Input placeholder="End year" type="number" value={e.end_year ?? ""} onChange={(x) => s({ end_year: x.target.value ? Number(x.target.value) : null })} />
            <Textarea className="sm:col-span-2" rows={2} placeholder="Description" value={e.description} onChange={(x) => s({ description: x.target.value })} />
          </div>} />
      </Card>
      <Card title="Projects">
        <ListEditor<Project> items={p.projects} onChange={(projects) => set({ projects })} empty="No projects." addLabel="Add project" blank={{ name: "", description: "", technologies: [] }}
          render={(e, s) => <div className="grid gap-2">
            <div className="grid gap-2 sm:grid-cols-2"><Input placeholder="Project name" value={e.name} onChange={(x) => s({ name: x.target.value })} /><Input placeholder="Subtitle" value={e.subtitle ?? ""} onChange={(x) => s({ subtitle: x.target.value })} /></div>
            <Textarea rows={2} placeholder="What it does and what you built" value={e.description} onChange={(x) => s({ description: x.target.value })} />
            <TagInput values={e.technologies} onChange={(technologies) => s({ technologies })} placeholder="Technologies" />
          </div>} />
      </Card>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Languages">
          <ListEditor<LanguageSkill> items={p.languages} onChange={(languages) => set({ languages })} empty="No languages." addLabel="Add language" blank={{ language: "", level: "", cefr: "B2" }}
            render={(e, s) => <div className="grid grid-cols-2 gap-2">
              <Input placeholder="Language" value={e.language} onChange={(x) => s({ language: x.target.value })} />
              <Select value={e.cefr ?? ""} onChange={(x) => s({ cefr: x.target.value })}><option value="">Level</option>{CEFR.map((c) => <option key={c} value={c}>{c}</option>)}</Select>
            </div>} />
        </Card>
        <Card title="Certifications">
          <ListEditor items={p.certifications} onChange={(certifications) => set({ certifications })} empty="No certifications." addLabel="Add certification" blank={{ name: "" }}
            render={(e, s) => <Input placeholder="Certification" value={e.name} onChange={(x) => s({ name: x.target.value })} />} />
        </Card>
      </div>
      <div className="sticky bottom-4 flex justify-end gap-2 rounded-xl border border-slate-200 bg-white/90 p-3 shadow-lg backdrop-blur">
        {dirty && <span className="mr-auto self-center text-sm text-amber-700">Unsaved changes</span>}
        <Button variant="secondary" disabled={!dirty} onClick={() => setP(profile)}>Discard</Button>
        <Button onClick={() => save.mutate(true)} loading={save.isPending} disabled={syncing || (!dirty && profile.reviewed)}>{profile.reviewed ? "Save profile" : "Confirm profile"}</Button>
      </div>
    </div>
  );
}

const SENIORITY = ["internship", "entry", "junior", "mid", "senior"];
const EMPLOYMENT = ["internship", "full_time", "part_time", "contract", "freelance"];
const ARRANGEMENTS = ["onsite", "hybrid", "remote"];
const WEIGHT_LABEL: Record<string, string> = { skills: "Skills", experience: "Experience", education: "Education", title: "Title / field", location: "Location", languages: "Languages" };

function Checks({ options, values, onChange }: { options: string[]; values: string[]; onChange: (v: string[]) => void }) {
  return (
    <div className="flex flex-wrap gap-2">
      {options.map((o) => (
        <label key={o} className={"cursor-pointer rounded-lg border px-3 py-1.5 text-sm transition " + (values.includes(o) ? "border-brand-500 bg-brand-50 text-brand-700" : "border-slate-300 text-slate-600 hover:bg-slate-50")}>
          <input type="checkbox" className="sr-only" checked={values.includes(o)} onChange={() => onChange(values.includes(o) ? values.filter((v) => v !== o) : [...values, o])} />
          {o.replace("_", " ")}
        </label>
      ))}
    </div>
  );
}

function PreferencesEditor() {
  const { data } = useApiQuery<Preferences>(["preferences"], "/preferences");
  const [p, setP] = useState<Preferences | null>(null);
  useEffect(() => { if (data) setP(data); }, [data]);
  const save = useApiMutation((body: Preferences) => api.put<Preferences>("/preferences", body), { invalidate: [["preferences"], ["jobs"], ["stats"]], success: "Preferences saved. Matches recalculated." });
  if (!p) return <Spinner />;
  const set = (patch: Partial<Preferences>) => setP({ ...p, ...patch });
  const total = Object.values(p.matching_weights).reduce((a, b) => a + b, 0);

  return (
    <div className="space-y-6">
      <Card title="What you are looking for">
        <div className="grid gap-4">
          <Field label="Fields"><TagInput values={p.fields} onChange={(fields) => set({ fields })} /></Field>
          <Field label="Keywords" hint="Used to search job sources."><TagInput values={p.keywords} onChange={(keywords) => set({ keywords })} /></Field>
          <Field label="Seniority"><Checks options={SENIORITY} values={p.seniority_levels} onChange={(seniority_levels) => set({ seniority_levels })} /></Field>
          <Field label="Employment type"><Checks options={EMPLOYMENT} values={p.employment_types} onChange={(employment_types) => set({ employment_types })} /></Field>
          <Field label="Work arrangement"><Checks options={ARRANGEMENTS} values={p.work_arrangements} onChange={(work_arrangements) => set({ work_arrangements })} /></Field>
          <Field label="Application languages" hint="E-mails are written only in these languages. French is the default for Moroccan employers."><Checks options={["fr", "en", "ar"]} values={p.application_languages} onChange={(v) => set({ application_languages: v as Preferences["application_languages"] })} /></Field>
        </div>
      </Card>
      <Card title="Where">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="I live in"><Input value={p.candidate_country} onChange={(e) => set({ candidate_country: e.target.value })} /></Field>
          <Field label="Cities (empty = all cities)"><TagInput values={p.local_cities} onChange={(local_cities) => set({ local_cities })} /></Field>
          <div className="sm:col-span-2 space-y-1">
            <Toggle label="Include local jobs" checked={p.include_local} onChange={(include_local) => set({ include_local })} />
            <Toggle label="Include worldwide remote jobs" description="Only offers open to candidates in your country are kept as eligible." checked={p.include_worldwide_remote} onChange={(include_worldwide_remote) => set({ include_worldwide_remote })} />
            <Toggle label="Include freelance missions" checked={p.include_freelance} onChange={(include_freelance) => set({ include_freelance })} />
          </div>
          <Field label="Excluded countries"><TagInput values={p.excluded_countries} onChange={(excluded_countries) => set({ excluded_countries })} /></Field>
          <Field label="Maximum offer age (days)"><Input type="number" min={1} max={120} value={p.max_job_age_days} onChange={(e) => set({ max_job_age_days: Number(e.target.value) })} /></Field>
        </div>
      </Card>
      <Card title="Exclusions">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Excluded keywords"><TagInput values={p.excluded_keywords} onChange={(excluded_keywords) => set({ excluded_keywords })} /></Field>
          <Field label="Excluded companies"><TagInput values={p.excluded_companies} onChange={(excluded_companies) => set({ excluded_companies })} /></Field>
        </div>
      </Card>
      <Card title="Matching weights" action={<Badge tone={total === 100 ? "green" : "amber"}>Total {total}</Badge>}>
        <div className="grid gap-4 sm:grid-cols-2">
          {Object.entries(WEIGHT_LABEL).map(([k, name]) => (
            <Field key={k} label={`${name}: ${p.matching_weights[k] ?? 0}`}>
              <input type="range" min={0} max={60} value={p.matching_weights[k] ?? 0} className="w-full accent-brand-600" onChange={(e) => set({ matching_weights: { ...p.matching_weights, [k]: Number(e.target.value) } })} />
            </Field>
          ))}
        </div>
        <p className="mt-2 text-xs text-slate-500">Weights are normalised automatically, so they do not need to add up to exactly 100.</p>
      </Card>
      <div className="flex justify-end"><Button onClick={() => save.mutate(p)} loading={save.isPending}>Save preferences</Button></div>
    </div>
  );
}

export default function Profile() {
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as "profile" | "preferences") ?? "profile";
  const { data: profile, isLoading, isFetching, error } = useApiQuery<ProfileT>(["profile"], "/profile");
  return (
    <>
      <PageHeader title="Profile & CV" description="Your profile is the single source of truth for every application." />
      {params.get("welcome") && <div className="mb-4"><Alert tone="green">Welcome! Start by uploading your CV. Your preferences are already set to sensible defaults you can change in the Preferences tab.</Alert></div>}
      <Tabs tabs={[{ value: "profile", label: "Profile" }, { value: "preferences", label: "Job preferences" }]} value={tab} onChange={(v) => setParams({ tab: v })} />
      <div className="mt-6">
        {tab === "preferences" ? <PreferencesEditor /> : (
          <div className="grid gap-6 xl:grid-cols-3">
            <div className="space-y-6 xl:col-span-1"><CVUpload /><GitHubImport /></div>
            <div className="xl:col-span-2">
              {isLoading ? <Spinner /> : profile ? <ProfileEditor key={profile.updated_at} profile={profile} syncing={isFetching} /> : error?.status === 404 ? <Alert>Upload your CV to create your profile.</Alert> : null}
            </div>
          </div>
        )}
      </div>
    </>
  );
}
