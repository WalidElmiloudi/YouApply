import { AlertTriangle, Download, FileSpreadsheet, Mail, Plus, ShieldCheck, Trash2, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Alert, Badge, Button, Card, Field, Input, Modal, PageHeader, Select, Spinner, Tabs, Toggle } from "../components/ui";
import { useApiMutation, useApiQuery } from "../hooks/useApi";
import { useToast } from "../hooks/useToast";
import { api, auth, download } from "../services/api";
import { fmtDate } from "../services/format";
import type { Automation, EmailAccount, LLMSettings, Source } from "../types";

type Tab = "email" | "automation" | "notifications" | "sources" | "ai" | "data";

function EmailSettings() {
  const [params] = useSearchParams();
  const { data: accounts } = useApiQuery<EmailAccount[]>(["accounts"], "/email-accounts");
  const { data: providers } = useApiQuery<Record<string, boolean>>(["providers"], "/email-accounts/providers");
  const [smtpOpen, setSmtpOpen] = useState(false);
  const [smtp, setSmtp] = useState({ email_address: "", display_name: "", smtp_host: "", smtp_port: 587, smtp_username: "", smtp_password: "" });
  const inv = { invalidate: [["accounts"]] };
  const addSmtp = useApiMutation(() => api.post("/email-accounts/smtp", smtp), { ...inv, success: "SMTP account added.", onSuccess: () => setSmtpOpen(false) });
  const addMock = useApiMutation(() => api.post("/email-accounts/mock"), { ...inv, success: "Demo outbox added." });
  const oauth = useApiMutation((p: string) => api.get<{ authorization_url: string }>(`/email-accounts/oauth/${p}/start`), { onSuccess: (r) => location.assign(r.authorization_url) });
  const makeDefault = useApiMutation((id: number) => api.post(`/email-accounts/${id}/default`), { ...inv, success: "Default account changed." });
  const test = useApiMutation((id: number) => api.post<{ status: string }>(`/email-accounts/${id}/test`), { success: "Test e-mail sent to your own address." });
  const remove = useApiMutation((id: number) => api.del(`/email-accounts/${id}`), { ...inv, success: "Account disconnected and its tokens deleted." });

  return (
    <div className="space-y-6">
      {params.get("oauth") === "connected" && <Alert tone="green">Your e-mail account is connected.</Alert>}
      {params.get("oauth") === "error" && <Alert tone="red">The account could not be connected. Please try again.</Alert>}
      <Card title="Sending accounts" action={<span className="flex gap-2">
        {providers?.gmail && <Button size="sm" variant="secondary" onClick={() => oauth.mutate("gmail")}>Connect Gmail</Button>}
        {providers?.outlook && <Button size="sm" variant="secondary" onClick={() => oauth.mutate("outlook")}>Connect Outlook</Button>}
        <Button size="sm" variant="secondary" onClick={() => setSmtpOpen(true)}><Plus className="h-3.5 w-3.5" />SMTP</Button>
        {providers?.mock && <Button size="sm" variant="ghost" onClick={() => addMock.mutate(undefined)}>Demo outbox</Button>}
      </span>}>
        {!accounts?.length ? <p className="text-sm text-slate-500">No account connected. Applications cannot be sent until you connect one.</p> : (
          <ul className="divide-y divide-slate-100">
            {accounts.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center gap-3 py-3 text-sm">
                <Mail className="h-4 w-4 text-slate-400" />
                <span className="font-medium text-slate-800">{a.email_address}</span>
                <Badge tone="slate">{a.provider}</Badge>
                {a.is_default && <Badge tone="green">Default</Badge>}
                {a.status !== "active" && <Badge tone="red">{a.status}</Badge>}
                <span className="ml-auto flex gap-1">
                  {!a.is_default && <Button size="sm" variant="ghost" onClick={() => makeDefault.mutate(a.id)}>Make default</Button>}
                  <Button size="sm" variant="ghost" onClick={() => test.mutate(a.id)} loading={test.isPending}>Send test to myself</Button>
                  <Button size="sm" variant="ghost" onClick={() => confirm(`Disconnect ${a.email_address}?`) && remove.mutate(a.id)}><Trash2 className="h-3.5 w-3.5" /></Button>
                </span>
              </li>
            ))}
          </ul>
        )}
        {!providers?.gmail && !providers?.outlook && <p className="mt-3 text-xs text-slate-500">Gmail and Outlook sign-in appear here once the administrator configures OAuth (see docs/email_integration.md).</p>}
      </Card>
      <Alert><ShieldCheck className="mr-1 inline h-4 w-4" />Passwords and tokens are encrypted at rest and never shown again. Gmail/Outlook access only requests permission to send e-mail (and to create drafts for Gmail).</Alert>
      <Modal open={smtpOpen} onClose={() => setSmtpOpen(false)} title="Add an SMTP account">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="E-mail address" className="sm:col-span-2"><Input type="email" value={smtp.email_address} onChange={(e) => setSmtp({ ...smtp, email_address: e.target.value, smtp_username: !smtp.smtp_username || smtp.smtp_username === smtp.email_address ? e.target.value : smtp.smtp_username })} /></Field>
          <Field label="Display name" className="sm:col-span-2"><Input value={smtp.display_name} onChange={(e) => setSmtp({ ...smtp, display_name: e.target.value })} /></Field>
          <Field label="SMTP host"><Input value={smtp.smtp_host} onChange={(e) => setSmtp({ ...smtp, smtp_host: e.target.value })} placeholder="smtp.gmail.com" /></Field>
          <Field label="Port"><Input type="number" value={smtp.smtp_port} onChange={(e) => setSmtp({ ...smtp, smtp_port: Number(e.target.value) })} /></Field>
          <Field label="Username" hint="Usually your full e-mail address (required for Gmail and Outlook)."><Input value={smtp.smtp_username} onChange={(e) => setSmtp({ ...smtp, smtp_username: e.target.value })} /></Field>
          <Field label="Password" hint="Gmail: an app password (16 letters) from myaccount.google.com/apppasswords, not your normal password."><Input type="password" autoComplete="new-password" value={smtp.smtp_password} onChange={(e) => setSmtp({ ...smtp, smtp_password: e.target.value })} /></Field>
        </div>
        <div className="mt-5 flex justify-end gap-2"><Button variant="secondary" onClick={() => setSmtpOpen(false)}>Cancel</Button><Button onClick={() => addSmtp.mutate(undefined)} loading={addSmtp.isPending}>Save</Button></div>
      </Modal>
    </div>
  );
}

function useAutomation() {
  const { data } = useApiQuery<Automation>(["automation"], "/settings/automation");
  const save = useApiMutation((patch: Record<string, unknown>) => api.put<Automation>("/settings/automation", patch), { invalidate: [["automation"]], success: "Settings saved." });
  return { data, save };
}

function AutomationSettings() {
  const { data: a, save } = useAutomation();
  const [consentOpen, setConsentOpen] = useState(false);
  const [agree, setAgree] = useState(false);
  if (!a) return <Spinner />;
  const modes = [
    { value: "draft", title: "Drafts only", text: "Prepare e-mails, never send. You copy or send them yourself." },
    { value: "approval", title: "Approval required (recommended)", text: "Each e-mail is sent only after you review and approve it." },
    { value: "auto", title: "Automatic within rules", text: "Strong matches with a verified HR e-mail are sent automatically, within your limits." },
  ] as const;
  return (
    <div className="space-y-6">
      {a.sending_paused && <Alert tone="amber"><AlertTriangle className="mr-1 inline h-4 w-4" />Sending is paused. Nothing will be sent, even approved applications.</Alert>}
      <Card title="Sending mode" action={<Button size="sm" variant={a.sending_paused ? "success" : "danger"} onClick={() => save.mutate({ sending_paused: !a.sending_paused })}>{a.sending_paused ? "Resume sending" : "Pause all sending"}</Button>}>
        <div className="grid gap-3 md:grid-cols-3">
          {modes.map((m) => (
            <button key={m.value} onClick={() => (m.value === "auto" ? (setAgree(false), setConsentOpen(true)) : save.mutate({ send_mode: m.value }))}
              className={"rounded-xl border p-4 text-left transition " + (a.send_mode === m.value ? "border-brand-500 bg-brand-50 ring-1 ring-brand-500" : "border-slate-200 hover:border-slate-300")}>
              <p className="font-medium text-slate-900">{m.title}</p><p className="mt-1 text-xs text-slate-600">{m.text}</p>
            </button>
          ))}
        </div>
        {a.send_mode === "auto" && a.auto_send_consent_at && <p className="mt-3 text-xs text-slate-500">Automatic sending authorised on {fmtDate(a.auto_send_consent_at)}.</p>}
      </Card>
      <Card title="Limits & rules">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Maximum e-mails per day" hint="1 to 50"><Input type="number" min={1} max={50} defaultValue={a.daily_send_limit} onBlur={(e) => save.mutate({ daily_send_limit: Number(e.target.value) })} /></Field>
          <Field label="Wait before contacting the same company again (days)"><Input type="number" min={7} max={365} defaultValue={a.company_cooldown_days} onBlur={(e) => save.mutate({ company_cooldown_days: Number(e.target.value) })} /></Field>
          <Field label="Prepare drafts automatically from score"><Input type="number" min={0} max={100} defaultValue={a.auto_prepare_min_score} onBlur={(e) => save.mutate({ auto_prepare_min_score: Number(e.target.value) })} /></Field>
          <Field label="Automatic sending minimum score" hint="Applies only in automatic mode (55–100)."><Input type="number" min={55} max={100} defaultValue={a.auto_send_min_score} onBlur={(e) => save.mutate({ auto_send_min_score: Number(e.target.value) })} /></Field>
          <div className="sm:col-span-2 space-y-1">
            <Toggle label="Attach a generated cover letter (PDF)" checked={a.generate_cover_letters} onChange={(v) => save.mutate({ generate_cover_letters: v })} />
            <Toggle label="Tailor the CV to each offer" description="One page built only from your profile: relevant skills and projects first, unrelated ones left out. Nothing is added." checked={a.tailor_cv} onChange={(v) => save.mutate({ tailor_cv: v })} />
            <Toggle label="Automatic mode: only verified official HR addresses" checked={a.auto_send_require_verified_contact} onChange={(v) => save.mutate({ auto_send_require_verified_contact: v })} />
            <Toggle label="Search for new jobs automatically" checked={a.discovery_enabled} onChange={(v) => save.mutate({ discovery_enabled: v })} />
          </div>
        </div>
      </Card>
      <Modal open={consentOpen} onClose={() => setConsentOpen(false)} title="Authorise automatic sending?">
        <div className="space-y-3 text-sm text-slate-700">
          <p>In automatic mode, applications are sent <strong>without asking you each time</strong>, but only when all of these are true:</p>
          <ul className="list-inside list-disc space-y-1 text-slate-600">
            <li>match score is at least {a.auto_send_min_score}, and you are eligible for the job;</li>
            <li>the offer asks for applications by e-mail, and the HR address is public{a.auto_send_require_verified_contact ? " and verified" : ""};</li>
            <li>you have not applied to this job or contacted this company in the last {a.company_cooldown_days} days;</li>
            <li>fewer than {a.daily_send_limit} e-mails have been sent today.</li>
          </ul>
          <p>You can pause sending or switch back to approval mode at any time.</p>
          <label className="flex items-start gap-2 rounded-lg bg-slate-50 p-3"><input type="checkbox" className="mt-0.5" checked={agree} onChange={(e) => setAgree(e.target.checked)} /><span>I authorise this application to send e-mails on my behalf under these rules.</span></label>
        </div>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConsentOpen(false)}>Cancel</Button>
          <Button disabled={!agree} loading={save.isPending} onClick={() => save.mutate({ send_mode: "auto", confirm_auto_send: true }, { onSuccess: () => setConsentOpen(false) })}>Enable automatic sending</Button>
        </div>
      </Modal>
    </div>
  );
}

function NotificationSettings() {
  const { data: a, save } = useAutomation();
  const [discord, setDiscord] = useState("");
  const test = useApiMutation(() => api.post<{ results: { channel: string; status: string; error?: string }[] }>("/notifications/test"), {
    success: (r) => r.results.map((x) => `${x.channel}: ${x.status}${x.error ? ` (${x.error})` : ""}`).join(" · "),
  });
  if (!a) return <Spinner />;
  const channels = ["in_app", "email", "telegram", "discord"];
  const categories = ["excellent", "good", "potential"];
  return (
    <div className="space-y-6">
      <Card title="When to notify" action={<Button size="sm" variant="secondary" onClick={() => test.mutate(undefined)} loading={test.isPending}>Send a test</Button>}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Minimum match score"><Input type="number" min={0} max={100} defaultValue={a.notification_min_score} onBlur={(e) => save.mutate({ notification_min_score: Number(e.target.value) })} /></Field>
          <Field label="Frequency"><Select value={a.notification_frequency} onChange={(e) => save.mutate({ notification_frequency: e.target.value })}><option value="immediate">As soon as found</option><option value="daily">Daily digest</option></Select></Field>
          <Field label="Maximum notifications per day"><Input type="number" min={1} max={200} defaultValue={a.max_daily_notifications} onBlur={(e) => save.mutate({ max_daily_notifications: Number(e.target.value) })} /></Field>
          <Field label="Categories">
            <div className="flex flex-wrap gap-3 pt-1.5">{categories.map((c) => <label key={c} className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={a.notification_categories.includes(c)} onChange={() => save.mutate({ notification_categories: a.notification_categories.includes(c) ? a.notification_categories.filter((x) => x !== c) : [...a.notification_categories, c] })} />{c}</label>)}</div>
          </Field>
        </div>
      </Card>
      <Card title="Channels">
        <div className="space-y-4">
          <div className="flex flex-wrap gap-3">{channels.map((c) => <label key={c} className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={a.notification_channels.includes(c)} onChange={() => save.mutate({ notification_channels: a.notification_channels.includes(c) ? a.notification_channels.filter((x) => x !== c) : [...a.notification_channels, c] })} />{c.replace("_", "-")}</label>)}</div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Notification e-mail" hint="Requires the server's SMTP settings."><Input type="email" defaultValue={a.notification_email ?? ""} onBlur={(e) => e.target.value !== (a.notification_email ?? "") && save.mutate({ notification_email: e.target.value || null })} /></Field>
            <Field label="Telegram chat ID" hint="Start a chat with the bot, then get your chat id from @userinfobot."><Input defaultValue={a.telegram_chat_id ?? ""} onBlur={(e) => e.target.value !== (a.telegram_chat_id ?? "") && save.mutate({ telegram_chat_id: e.target.value || null })} /></Field>
            <Field label="Discord webhook URL" className="sm:col-span-2" hint={a.discord_configured ? "A webhook is configured (stored encrypted). Paste a new one to replace it." : "Server settings → Integrations → Webhooks."}>
              <div className="flex gap-2"><Input type="password" value={discord} onChange={(e) => setDiscord(e.target.value)} placeholder={a.discord_configured ? "••••••••" : "https://discord.com/api/webhooks/…"} /><Button variant="secondary" disabled={!discord} onClick={() => save.mutate({ discord_webhook_url: discord }, { onSuccess: () => setDiscord("") })}>Save</Button></div>
            </Field>
          </div>
        </div>
      </Card>
    </div>
  );
}

function SourceSettings() {
  const { data: sources } = useApiQuery<Source[]>(["sources"], "/sources");
  const { data: prefs } = useApiQuery<{ enabled_sources: string[] } & Record<string, unknown>>(["preferences"], "/preferences");
  const save = useApiMutation((enabled: string[]) => api.put("/preferences", { ...prefs, enabled_sources: enabled }), { invalidate: [["preferences"], ["jobs"]], success: "Sources updated." });
  if (!sources || !prefs) return <Spinner />;
  return (
    <Card title="Job sources">
      <p className="mb-4 text-sm text-slate-500">Only official APIs, public feeds and pages whose robots.txt allows it are read, at a polite rate. LinkedIn, Indeed, Glassdoor and similar sites are supported through manual import only.</p>
      <ul className="divide-y divide-slate-100">
        {sources.map((s) => (
          <li key={s.key} className="flex flex-wrap items-center gap-3 py-3 text-sm">
            <input type="checkbox" disabled={!s.enabled} checked={prefs.enabled_sources.includes(s.key)} onChange={() => save.mutate(prefs.enabled_sources.includes(s.key) ? prefs.enabled_sources.filter((x) => x !== s.key) : [...prefs.enabled_sources, s.key])} />
            <span className="font-medium text-slate-800">{s.name}</span><Badge tone="slate">{s.kind}</Badge>
            {!s.enabled && <Badge tone="amber">Disabled on this server</Badge>}
            <span className="ml-auto text-xs text-slate-400">{s.last_run_at ? `${fmtDate(s.last_run_at)}: ${s.last_status}` : "never run"}</span>
            {s.attribution && <p className="w-full pl-7 text-xs text-slate-400">{s.attribution}{s.terms_url && <> · <a className="underline" href={s.terms_url} target="_blank" rel="noreferrer">terms</a></>}</p>}
          </li>
        ))}
      </ul>
    </Card>
  );
}

function AISettings() {
  const { data } = useApiQuery<LLMSettings>(["llm"], "/settings/llm");
  const [form, setForm] = useState<LLMSettings | null>(null);
  useEffect(() => { if (data) setForm({ ...data, api_key: "" }); }, [data]);
  const save = useApiMutation((body: LLMSettings) => api.put<LLMSettings>("/settings/llm", { ...body, api_key: body.api_key || null }), { invalidate: [["llm"]], success: "AI settings saved." });
  if (!form) return <Spinner />;
  return (
    <Card title="AI provider">
      <p className="mb-4 text-sm text-slate-500">The app works fully without an AI provider, using rule-based parsing, matching and templates. An AI provider improves CV extraction and writing. Every AI output is checked against your CV, and anything not found in it is discarded.</p>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Provider"><Select value={form.provider} onChange={(e) => setForm({ ...form, provider: e.target.value as LLMSettings["provider"] })}>
          <option value="heuristic">None (rule-based, offline)</option><option value="anthropic">Anthropic Claude</option><option value="openai_compatible">OpenAI-compatible (OpenAI, Ollama, Groq, Mistral…)</option>
        </Select></Field>
        {form.provider !== "heuristic" && <>
          <Field label="Model" hint={form.provider === "anthropic" ? "Default: claude-opus-5-5" : "e.g. gpt-4o-mini, llama3.1"}><Input value={form.model ?? ""} onChange={(e) => setForm({ ...form, model: e.target.value || null })} /></Field>
          {form.provider === "openai_compatible" && <Field label="Base URL"><Input value={form.base_url ?? ""} onChange={(e) => setForm({ ...form, base_url: e.target.value || null })} placeholder="https://api.openai.com/v1" /></Field>}
          <Field label="API key" hint={data?.api_key_set ? "A key is stored (encrypted). Leave empty to keep it." : undefined}><Input type="password" autoComplete="off" value={form.api_key ?? ""} onChange={(e) => setForm({ ...form, api_key: e.target.value })} /></Field>
        </>}
      </div>
      <div className="mt-4 flex justify-end"><Button onClick={() => save.mutate(form)} loading={save.isPending}>Save</Button></div>
    </Card>
  );
}

function DataSettings() {
  const toast = useToast();
  const navigate = useNavigate();
  const fileRef = useRef<HTMLInputElement>(null);
  const { data: a, save } = useAutomation();
  const sync = useApiMutation(() => api.post("/exports/excel/sync"), { invalidate: [["jobs"], ["applications"]], success: "Workbook regenerated; your manual edits were kept." });
  const upload = useApiMutation((f: File) => { const fd = new FormData(); fd.append("file", f); return api.post<{ imported_edits: number }>("/exports/excel/upload", fd); }, { invalidate: [["jobs"], ["applications"]], success: (r) => `${r.imported_edits} edits imported from your workbook.` });
  const del = useApiMutation(() => api.del("/privacy/account"), { onSuccess: () => { auth.clear(); navigate("/login"); } });
  const [confirmText, setConfirmText] = useState("");
  const dl = (path: string, name: string) => download(path, name).catch(() => toast("Download failed", "error"));
  return (
    <div className="space-y-6">
      <Card title="Excel tracker">
        <p className="mb-4 text-sm text-slate-500"><FileSpreadsheet className="mr-1 inline h-4 w-4" /><strong>AI_Job_Applications.xlsx</strong> has two sheets: Job Opportunities and Applications. Edits you make to the Notes, status, follow-up and result columns are kept when the file is regenerated.</p>
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => dl("/exports/excel", "AI_Job_Applications.xlsx")}><Download className="h-4 w-4" />Download workbook</Button>
          <Button variant="secondary" onClick={() => sync.mutate(undefined)} loading={sync.isPending}>Regenerate now</Button>
          <Button variant="secondary" onClick={() => fileRef.current?.click()} loading={upload.isPending}><Upload className="h-4 w-4" />Upload edited workbook</Button>
          <input ref={fileRef} type="file" accept=".xlsx" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); e.target.value = ""; }} />
          <Button variant="ghost" onClick={() => dl("/exports/csv?sheet=jobs", "jobs.csv")}>Jobs CSV</Button>
          <Button variant="ghost" onClick={() => dl("/exports/csv?sheet=applications", "applications.csv")}>Applications CSV</Button>
        </div>
        {a && <div className="mt-4"><Toggle label="Keep the workbook updated automatically" checked={a.excel_auto_sync} onChange={(v) => save.mutate({ excel_auto_sync: v })} /></div>}
      </Card>
      <Card title="Privacy">
        <div className="space-y-4">
          {a && <Field label="Delete old unmatched jobs and logs after (days)"><Input type="number" min={30} max={3650} className="max-w-xs" defaultValue={a.data_retention_days} onBlur={(e) => save.mutate({ data_retention_days: Number(e.target.value) })} /></Field>}
          <Button variant="secondary" onClick={() => dl("/privacy/export", "my_data.json")}><Download className="h-4 w-4" />Export all my data (JSON)</Button>
          <div className="rounded-lg border border-rose-200 bg-rose-50 p-4">
            <p className="text-sm font-medium text-rose-800">Delete my account</p>
            <p className="mt-1 text-xs text-rose-700">Permanently deletes your profile, CVs, applications, generated files, connected accounts and tokens. Type DELETE to confirm.</p>
            <div className="mt-3 flex gap-2"><Input className="max-w-[10rem]" value={confirmText} onChange={(e) => setConfirmText(e.target.value)} /><Button variant="danger" disabled={confirmText !== "DELETE"} loading={del.isPending} onClick={() => del.mutate(undefined)}><Trash2 className="h-4 w-4" />Delete everything</Button></div>
          </div>
        </div>
      </Card>
    </div>
  );
}

export default function Settings() {
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as Tab) ?? "email";
  const tabs: { value: Tab; label: string }[] = [
    { value: "email", label: "E-mail accounts" }, { value: "automation", label: "Sending & automation" }, { value: "notifications", label: "Notifications" },
    { value: "sources", label: "Job sources" }, { value: "ai", label: "AI provider" }, { value: "data", label: "Export & privacy" },
  ];
  return (
    <>
      <PageHeader title="Settings" />
      <Tabs tabs={tabs} value={tab} onChange={(v) => setParams({ tab: v })} />
      <div className="mt-6 max-w-4xl">
        {tab === "email" && <EmailSettings />}
        {tab === "automation" && <AutomationSettings />}
        {tab === "notifications" && <NotificationSettings />}
        {tab === "sources" && <SourceSettings />}
        {tab === "ai" && <AISettings />}
        {tab === "data" && <DataSettings />}
      </div>
    </>
  );
}
