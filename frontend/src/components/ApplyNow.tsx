import { CheckCircle2, ExternalLink, FileText, Send, Settings as SettingsIcon } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Alert, Badge, Button, Modal } from "./ui";
import { useApiMutation, useApiQuery } from "../hooks/useApi";
import { api, download } from "../services/api";
import type { Application, EmailAccount, JobDetail } from "../types";

const SKIP_KEY = "youapply.oneClickApply";

/** "Apply now": e-mail offers are prepared and sent from the user's mailbox (the click is the approval);
 *  website offers open the employer's page with the tailored CV and cover letter ready. */
export function ApplyNow({ job, existing, language }: { job: JobDetail; existing?: Application; language?: string }) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const { data: accounts } = useApiQuery<EmailAccount[]>(["accounts"], "/email-accounts");
  const [app, setApp] = useState<Application | null>(null);
  const [skip, setSkip] = useState(() => localStorage.getItem(SKIP_KEY) === "1");
  const mailbox = accounts?.find((a) => a.is_default) ?? accounts?.[0];
  const isEmail = job.application_method === "direct_email";
  const refresh = () => ["applications", "stats", "notifications"].forEach((k) => client.invalidateQueries({ queryKey: [k] }));

  const send = useApiMutation((id: number) => api.post<Application>(`/applications/${id}/approve`, { send_now: true }), {
    success: (a) => (a.status === "sent" ? `Application sent to ${a.recipient_email}.` : `Sending to ${a.recipient_email}…`),
    onSuccess: () => { refresh(); setApp(null); },
  });
  const prepare = useApiMutation(async (): Promise<Application> => {
    if (existing && ["draft", "pending_approval", "failed"].includes(existing.status)) {
      return api.get<Application>(`/applications/${existing.id}`);
    }
    return api.post<Application>("/applications", { job_id: job.id, language: language || null });
  }, {
    onSuccess: (a) => {
      refresh();
      if (isEmail && skip && mailbox && a.recipient_email) send.mutate(a.id);
      else setApp(a);
    },
  });

  const start = () => {
    if (!isEmail) window.open(job.apply_url || job.url, "_blank", "noopener"); // opened in the click, so it is not blocked
    prepare.mutate(undefined);
  };
  const toggleSkip = (v: boolean) => { setSkip(v); localStorage.setItem(SKIP_KEY, v ? "1" : "0"); };
  const markApplied = useApiMutation((id: number) => api.post(`/applications/${id}/mark-applied`), {
    success: "Marked as applied.", onSuccess: () => { refresh(); setApp(null); },
  });

  const canSend = isEmail && !!mailbox && !!app?.recipient_email;
  return (
    <>
      <Button className="w-full" onClick={start} loading={prepare.isPending || send.isPending}>
        {isEmail ? <><Send className="h-4 w-4" />Apply now</> : <><ExternalLink className="h-4 w-4" />Apply on the website</>}
      </Button>
      <p className="text-xs text-slate-500">
        {isEmail
          ? `Sends your e-mail, tailored CV and cover letter from ${mailbox ? mailbox.email_address : "your mailbox"}${skip ? " immediately" : " after one confirmation"}.`
          : "Opens the employer's page and prepares your tailored CV and cover letter to upload there."}
      </p>

      <Modal open={!!app} onClose={() => setApp(null)} title={isEmail ? "Send this application?" : "Your documents for this application"} wide>
        {app && (
          <div className="space-y-4 text-sm">
            {isEmail ? (
              <>
                {!mailbox && <Alert tone="amber">Connect your mailbox first (<Link className="underline" to="/settings">Settings → E-mail accounts</Link>). Applications are sent from your own address.</Alert>}
                {!app.recipient_email && <Alert tone="amber">No public HR e-mail was found for this offer. Open the draft to add one published by the company, or apply on their website.</Alert>}
                <dl className="grid grid-cols-[6rem_1fr] gap-y-1">
                  <dt className="text-slate-500">From</dt><dd>{mailbox?.email_address ?? "—"}</dd>
                  <dt className="text-slate-500">To</dt><dd className="font-medium">{app.recipient_email ?? "—"}</dd>
                  <dt className="text-slate-500">Subject</dt><dd>{app.draft?.subject}</dd>
                </dl>
                <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-3 font-sans text-slate-700">{app.draft?.body}</pre>
              </>
            ) : (
              <Alert>The employer's page opened in a new tab. Upload these documents there and submit, then come back and click <strong>I applied</strong>.</Alert>
            )}
            <div className="flex flex-wrap gap-2">
              {app.has_tailored_cv && <button onClick={() => download(`/applications/${app.id}/cv`, `CV_${app.company_name}.pdf`)}><Badge tone="brand"><FileText className="h-3 w-3" />Tailored CV (PDF)</Badge></button>}
              {app.has_cover_letter && <button onClick={() => download(`/applications/${app.id}/cover-letter`, `Cover_letter_${app.company_name}.pdf`)}><Badge tone="brand"><FileText className="h-3 w-3" />Cover letter (PDF)</Badge></button>}
            </div>
            {isEmail && (
              <label className="flex items-center gap-2 text-slate-600">
                <input type="checkbox" checked={skip} onChange={(e) => toggleSkip(e.target.checked)} />
                Next time, send as soon as I click “Apply now” (no confirmation)
              </label>
            )}
            <div className="flex flex-wrap justify-end gap-2 border-t border-slate-100 pt-3">
              <Button variant="ghost" onClick={() => navigate(`/applications?open=${app.id}`)}>Edit first</Button>
              {isEmail
                ? <Button onClick={() => send.mutate(app.id)} loading={send.isPending} disabled={!canSend}><Send className="h-4 w-4" />Send application</Button>
                : <Button onClick={() => markApplied.mutate(app.id)} loading={markApplied.isPending}><CheckCircle2 className="h-4 w-4" />I applied</Button>}
              {!mailbox && isEmail && <Link to="/settings"><Button variant="secondary"><SettingsIcon className="h-4 w-4" />Connect mailbox</Button></Link>}
            </div>
          </div>
        )}
      </Modal>
    </>
  );
}
