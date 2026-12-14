import { Building2, Globe, Linkedin, Mail } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, EmptyState, PageHeader, Spinner, Toggle } from "../components/ui";
import { useApiMutation, useApiQuery } from "../hooks/useApi";
import { api } from "../services/api";
import { fmtDate, label } from "../services/format";
import type { Company } from "../types";
import { VERIFICATION } from "./JobDetail";

export default function Contacts() {
  const [withContacts, setWithContacts] = useState(true);
  const { data, isLoading } = useApiQuery<Company[]>(["companies", withContacts], `/companies?with_contacts_only=${withContacts}`);
  const optOut = useApiMutation(({ id, opted_out }: { id: number; opted_out: boolean }) => api.patch(`/contacts/${id}`, { opted_out }), {
    invalidate: [["companies"]], success: "Contact updated.",
  });

  return (
    <>
      <PageHeader title="Companies & contacts" description="Only addresses published by the company (in the offer or on its official website) are listed, each with its source."
        actions={<Toggle label="Only companies with contacts" checked={withContacts} onChange={setWithContacts} />} />
      {isLoading ? <Spinner /> : !data?.length ? (
        <EmptyState icon={<Building2 className="h-8 w-8" />} title="No companies yet">Companies appear here once jobs are matched. Use “Research” on a job to look for public HR contacts.</EmptyState>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {data.map((c) => (
            <Card key={c.id} title={c.name} action={<span className="flex gap-2">
              {c.website && <a href={c.website} target="_blank" rel="noreferrer" className="text-slate-400 hover:text-brand-700" aria-label="Website"><Globe className="h-4 w-4" /></a>}
              {c.linkedin_url && <a href={c.linkedin_url} target="_blank" rel="noreferrer" className="text-slate-400 hover:text-brand-700" aria-label="LinkedIn"><Linkedin className="h-4 w-4" /></a>}
            </span>}>
              {c.summary && <p className="mb-3 line-clamp-3 text-sm text-slate-600">{c.summary}</p>}
              {c.contacts.length === 0 ? <p className="text-sm text-slate-400">HR e-mail: Not found</p> : (
                <ul className="divide-y divide-slate-100">
                  {c.contacts.map((ct) => {
                    const v = VERIFICATION[ct.verification_status] ?? { text: label(ct.verification_status), tone: "amber" as const };
                    return (
                      <li key={ct.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                        <Mail className="h-4 w-4 text-slate-400" />
                        <span className={ct.opted_out ? "text-slate-400 line-through" : "font-medium text-slate-800"}>{ct.email}</span>
                        <Badge tone={v.tone}>{v.text}</Badge>
                        <span className="text-xs text-slate-400">found {fmtDate(ct.retrieved_at)} · <a href={ct.source_url} target="_blank" rel="noreferrer" className="underline">source</a></span>
                        <Button size="sm" variant="ghost" className="ml-auto" onClick={() => optOut.mutate({ id: ct.id, opted_out: !ct.opted_out })}>{ct.opted_out ? "Allow" : "Do not contact"}</Button>
                      </li>
                    );
                  })}
                </ul>
              )}
              {c.researched_at && <p className="mt-2 text-xs text-slate-400">Researched {fmtDate(c.researched_at)}</p>}
            </Card>
          ))}
        </div>
      )}
    </>
  );
}
