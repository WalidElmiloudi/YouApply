import { CheckCircle2, FileText, Mail, PenLine, RefreshCw, Send, Trash2, XCircle } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Alert, Badge, Button, Card, EmptyState, Field, Input, Modal, PageHeader, Select, Spinner, Tabs, Textarea } from "../components/ui";
import { useApiMutation, useApiQuery } from "../hooks/useApi";
import { api, download } from "../services/api";
import { LANGUAGE, METHOD, STATUS_TONE, fmtDate, label, timeAgo } from "../services/format";
import type { Application } from "../types";
import { VERIFICATION } from "./JobDetail";

type Tab = "pending_approval" | "draft" | "approved" | "sent" | "failed" | "other" | "all";
const TABS: { value: Tab; label: string; statuses: string[] | null }[] = [
  { value: "pending_approval", label: "Awaiting approval", statuses: ["pending_approval"] },
  { value: "draft", label: "Drafts", statuses: ["draft"] },
  { value: "approved", label: "Approved", statuses: ["approved", "sending"] },
  { value: "sent", label: "Sent", statuses: ["sent", "applied_externally"] },
  { value: "failed", label: "Failed", statuses: ["failed"] },
  { value: "other", label: "Cancelled", statuses: ["cancelled"] },
  { value: "all", label: "All", statuses: null },
];

function ApplicationPanel({ id, onClose }: { id: number; onClose: () => void }) {
  const { data: app } = useApiQuery<Application>(["application", id], `/applications/${id}`);
  if (!app) return <Modal open onClose={onClose} title="Application"><Spinner /></Modal>;
  return <ApplicationEditor app={app} onClose={onClose} />;
}

function ApplicationEditor({ app, onClose }: { app: Application; onClose: () => void }) {
  const [subject, setSubject] = useState(app.draft?.subject ?? "");
  const [body, setBody] = useState(app.draft?.body ?? "");
  const [recipient, setRecipient] = useState(app.recipient_email ?? "");
  const [confirm, setConfirm] = useState(false);
  useEffect(() => { setSubject(app.draft?.subject ?? ""); setBody(app.draft?.body ?? ""); setRecipient(app.recipient_email ?? ""); }, [app]);
  const dirty = subject !== (app.draft?.subject ?? "") || body !== (app.draft?.body ?? "");
  const inv = { invalidate: [["applications"], ["application", app.id], ["stats"], ["jobs"]] };

  const save = useApiMutation(() => api.put<Application>(`/applications/${app.id}/draft`, { subject, body }), { ...inv, success: "Draft saved. It needs approval again." });
  const regenerate = useApiMutation((language: string | null) => api.post<Application>(`/applications/${app.id}/regenerate`, { language }), { ...inv, success: "New version generated." });
  const approve = useApiMutation((sendNow: boolean) => api.post<Application>(`/applications/${app.id}/approve`, { send_now: sendNow, recipient_email: recipient || null }),
    { ...inv, success: (a) => (a.status === "sent" ? `Sent to ${a.recipient_email}.` : "Approved. It will be sent by the scheduler."), onSuccess: () => setConfirm(false) });
  const send = useApiMutation(() => api.post<Application>(`/applications/${app.id}/send`), { ...inv, success: "Sent." });
  const cancel = useApiMutation(() => api.post<Application>(`/applications/${app.id}/cancel`), { ...inv, success: "Application cancelled." });
  const markApplied = useApiMutation(() => api.post<Application>(`/applications/${app.id}/mark-applied`), { ...inv, success: "Marked as applied." });
  const track = useApiMutation((patch: Partial<Application>) => api.patch<Application>(`/applications/${app.id}`, patch), { ...inv, success: "Tracking updated." });

  const editable = ["draft", "pending_approval", "approved", "failed"].includes(app.status);
  const isEmail = app.method === "direct_email" || !!app.recipient_email;
  const v = app.contact_verification ? VERIFICATION[app.contact_verification] : null;

  return (
    <Modal open onClose={onClose} title={`${app.job_title} — ${app.company_name}`} wide>
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <Badge tone={STATUS_TONE[app.status]}>{label(app.status)}</Badge>
          {app.match_score !== null && <Badge tone="brand">Score {Math.round(app.match_score)}</Badge>}
          <Badge tone="slate">{LANGUAGE[app.language]}</Badge>
          <Badge tone="slate">{METHOD[app.method] ?? app.method}</Badge>
          <Link to={`/jobs/${app.job_id}`} className="ml-auto text-xs text-brand-700 hover:underline">View job</Link>
        </div>
        {app.last_error && <Alert tone="red">Last error: {app.last_error}</Alert>}
        {!isEmail && <Alert>This offer is applied to through {METHOD[app.method]?.toLowerCase() ?? "the website"}. Download the tailored CV and use the text below as your cover letter, then mark it as applied.</Alert>}

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Recipient" hint={v ? <span>{v.text}{app.contact_source_url && <> · <a className="underline" href={app.contact_source_url} target="_blank" rel="noreferrer">source</a></>}</span> : "No public HR e-mail was found. Enter one only if it is published by the company."}>
            <Input value={recipient} disabled={!editable} onChange={(e) => setRecipient(e.target.value)} placeholder="Not found" />
          </Field>
          <Field label="Attachments">
            <div className="flex flex-wrap gap-2 pt-1.5 text-sm">
              {app.has_tailored_cv
                ? <button onClick={() => download(`/applications/${app.id}/cv`, `cv_tailored_${app.id}.pdf`)} className="inline-flex" title="One-page CV built from your profile for this offer: relevant skills and projects first"><Badge tone="brand"><FileText className="h-3 w-3" />Tailored CV (PDF)</Badge></button>
                : app.cv_filename && <Badge tone="slate"><FileText className="h-3 w-3" />{app.cv_filename}</Badge>}
              {app.has_cover_letter && <button onClick={() => download(`/applications/${app.id}/cover-letter`, `cover_letter_${app.id}.pdf`)} className="inline-flex"><Badge tone="brand"><FileText className="h-3 w-3" />Cover letter (PDF)</Badge></button>}
            </div>
          </Field>
        </div>
        <Field label="Subject"><Input value={subject} disabled={!editable} onChange={(e) => setSubject(e.target.value)} /></Field>
        <Field label={`Message${app.draft ? ` · version ${app.draft.version}, ${app.draft.generator === "user" ? "edited by you" : app.draft.generator === "llm" ? "AI-written" : "template"}` : ""}`}>
          <Textarea rows={14} value={body} disabled={!editable} onChange={(e) => setBody(e.target.value)} dir={app.language === "ar" ? "rtl" : "ltr"} className="font-[inherit] leading-relaxed" />
        </Field>

        {editable && (
          <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4">
            <Button variant="secondary" disabled={!dirty} loading={save.isPending} onClick={() => save.mutate(undefined)}><PenLine className="h-4 w-4" />Save edits</Button>
            <Select className="w-auto" defaultValue="" onChange={(e) => { if (e.target.value) regenerate.mutate(e.target.value === "same" ? null : e.target.value); e.target.value = ""; }}>
              <option value="" disabled>Regenerate…</option><option value="same">Another version</option><option value="fr">In French</option><option value="en">In English</option><option value="ar">In Arabic</option>
            </Select>
            <Button variant="ghost" loading={cancel.isPending} onClick={() => cancel.mutate(undefined)}><Trash2 className="h-4 w-4" />Cancel</Button>
            <div className="ml-auto flex gap-2">
              {!isEmail ? (
                <Button onClick={() => markApplied.mutate(undefined)} loading={markApplied.isPending}><CheckCircle2 className="h-4 w-4" />I applied</Button>
              ) : app.status === "approved" || app.status === "failed" && app.approved_at ? (
                <Button onClick={() => send.mutate(undefined)} loading={send.isPending}><Send className="h-4 w-4" />Send now</Button>
              ) : (
                <>
                  <Button variant="secondary" disabled={dirty || !recipient} onClick={() => approve.mutate(false)} loading={approve.isPending && !confirm}>Approve</Button>
                  <Button disabled={dirty || !recipient} onClick={() => setConfirm(true)}><Send className="h-4 w-4" />Approve & send</Button>
                </>
              )}
            </div>
          </div>
        )}
        {dirty && editable && <p className="text-right text-xs text-amber-700">Save your edits before approving.</p>}

        {["sent", "applied_externally"].includes(app.status) && (
          <div className="grid gap-3 border-t border-slate-100 pt-4 sm:grid-cols-4">
            <Field label="Follow-up date"><Input type="date" defaultValue={app.follow_up_date ?? ""} onBlur={(e) => e.target.value !== (app.follow_up_date ?? "") && track.mutate({ follow_up_date: e.target.value || null })} /></Field>
            <Field label="Response"><Select value={app.response_received} onChange={(e) => track.mutate({ response_received: e.target.value })}><option value="no">No</option><option value="yes">Yes</option></Select></Field>
            <Field label="Interview"><Select value={app.interview_status} onChange={(e) => track.mutate({ interview_status: e.target.value })}>{[...new Set(["none", "scheduled", "completed", "rejected", app.interview_status])].map((s) => <option key={s} value={s}>{label(s)}</option>)}</Select></Field>
            <Field label="Result"><Select value={app.final_result} onChange={(e) => track.mutate({ final_result: e.target.value })}>{[...new Set(["pending", "offer", "rejected", "withdrawn", "no_response", app.final_result])].map((s) => <option key={s} value={s}>{label(s)}</option>)}</Select></Field>
          </div>
        )}

        <details className="border-t border-slate-100 pt-3 text-sm">
          <summary className="cursor-pointer text-slate-500">History ({app.events.length})</summary>
          <ol className="mt-2 space-y-1">
            {app.events.map((e, i) => <li key={i} className="flex gap-3 text-xs"><span className="w-32 shrink-0 text-slate-400">{new Date(e.created_at).toLocaleString()}</span><span className="font-medium text-slate-700">{label(e.event_type)}</span><span className="truncate text-slate-500">{Object.entries(e.detail).map(([k, val]) => `${k}: ${String(val)}`).join(", ")}</span></li>)}
          </ol>
        </details>
      </div>

      <Modal open={confirm} onClose={() => setConfirm(false)} title="Send this application?">
        <p className="text-sm text-slate-600">This sends your e-mail, CV{app.has_cover_letter ? " and cover letter" : ""} to <strong>{recipient}</strong> now, from your connected e-mail account. It cannot be undone.</p>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirm(false)}>Not yet</Button>
          <Button onClick={() => approve.mutate(true)} loading={approve.isPending}><Send className="h-4 w-4" />Send</Button>
        </div>
      </Modal>
    </Modal>
  );
}

export default function Applications() {
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as Tab) ?? "pending_approval";
  const openId = Number(params.get("open")) || null;
  const { data: apps, isLoading } = useApiQuery<Application[]>(["applications"], "/applications");
  const counts = useMemo(() => Object.fromEntries(TABS.map((t) => [t.value, apps?.filter((a) => !t.statuses || t.statuses.includes(a.status)).length ?? 0])), [apps]);
  const visible = apps?.filter((a) => { const t = TABS.find((x) => x.value === tab)!; return !t.statuses || t.statuses.includes(a.status); }) ?? [];
  const setParam = (k: string, v: string | null) => { const n = new URLSearchParams(params); if (v) n.set(k, v); else n.delete(k); setParams(n, { replace: true }); };

  return (
    <>
      <PageHeader title="Applications" description="Every e-mail is a draft until you approve it." />
      <Tabs tabs={TABS.map((t) => ({ value: t.value, label: t.label, count: counts[t.value] }))} value={tab} onChange={(v) => setParam("tab", v)} />
      <div className="mt-4">
        {isLoading ? <Spinner /> : !visible.length ? (
          <EmptyState icon={<Mail className="h-8 w-8" />} title="Nothing here">Open a job and click “Prepare application”. Drafts for strong matches with a public HR e-mail are also prepared automatically.</EmptyState>
        ) : (
          <Card className="overflow-hidden" >
            <div className="-m-5 overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-slate-50 text-left text-xs text-slate-500"><tr><th className="px-4 py-2.5 font-medium">Position</th><th className="px-4 py-2.5 font-medium">Recipient</th><th className="px-4 py-2.5 font-medium">Score</th><th className="px-4 py-2.5 font-medium">Status</th><th className="px-4 py-2.5 font-medium">Updated</th></tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {visible.map((a) => (
                    <tr key={a.id} className="cursor-pointer hover:bg-slate-50" onClick={() => setParam("open", String(a.id))}>
                      <td className="px-4 py-3"><p className="font-medium text-slate-900">{a.job_title}</p><p className="text-xs text-slate-500">{a.company_name} · {LANGUAGE[a.language]}</p></td>
                      <td className="px-4 py-3 text-slate-600">{a.recipient_email ?? <span className="text-slate-400">{METHOD[a.method]}</span>}</td>
                      <td className="px-4 py-3">{a.match_score !== null ? Math.round(a.match_score) : "—"}</td>
                      <td className="px-4 py-3"><Badge tone={STATUS_TONE[a.status]}>{a.status === "failed" ? <XCircle className="h-3 w-3" /> : a.status === "approved" ? <RefreshCw className="h-3 w-3" /> : null}{label(a.status)}</Badge>{a.sent_at && <p className="mt-0.5 text-xs text-slate-400">{fmtDate(a.sent_at)}</p>}</td>
                      <td className="px-4 py-3 text-xs text-slate-500">{timeAgo(a.events.at(-1)?.created_at ?? a.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        )}
      </div>
      {openId && <ApplicationPanel id={openId} onClose={() => setParam("open", null)} />}
    </>
  );
}
