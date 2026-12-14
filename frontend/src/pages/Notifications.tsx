import { Bell, CheckCheck } from "lucide-react";
import { Link } from "react-router-dom";
import clsx from "clsx";
import { Badge, Button, EmptyState, PageHeader, Spinner } from "../components/ui";
import { useApiMutation, useApiQuery } from "../hooks/useApi";
import { api } from "../services/api";
import { label, timeAgo } from "../services/format";
import type { Notification } from "../types";

export default function Notifications() {
  const { data, isLoading } = useApiQuery<Notification[]>(["notifications"], "/notifications");
  const inv = { invalidate: [["notifications"]] };
  const readAll = useApiMutation(() => api.post("/notifications/read-all"), { ...inv, success: "All marked as read." });
  const read = useApiMutation((id: number) => api.post(`/notifications/${id}/read`), inv);

  return (
    <>
      <PageHeader title="Notifications" actions={<Button variant="secondary" onClick={() => readAll.mutate(undefined)}><CheckCheck className="h-4 w-4" />Mark all read</Button>} />
      {isLoading ? <Spinner /> : !data?.length ? <EmptyState icon={<Bell className="h-8 w-8" />} title="No notifications yet" /> : (
        <ul className="space-y-2">
          {data.map((n) => {
            const to = n.application_id ? `/applications?open=${n.application_id}` : n.job_id ? `/jobs/${n.job_id}` : null;
            const content = (
              <div className={clsx("rounded-xl border bg-white p-4 shadow-sm transition hover:border-brand-200", n.read_at ? "border-slate-200" : "border-brand-200 bg-brand-50/40")}>
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="font-medium text-slate-900">{!n.read_at && <span className="mr-2 inline-block h-2 w-2 rounded-full bg-brand-600" />}{n.title}</p>
                    <p className="prose-pre mt-1 text-sm text-slate-600">{n.body}</p>
                  </div>
                  <div className="flex shrink-0 flex-col items-end gap-1"><Badge tone="slate">{label(n.kind)}</Badge><span className="text-xs text-slate-400">{timeAgo(n.created_at)}</span></div>
                </div>
              </div>
            );
            return <li key={n.id} onClick={() => !n.read_at && read.mutate(n.id)}>{to ? <Link to={to}>{content}</Link> : content}</li>;
          })}
        </ul>
      )}
    </>
  );
}
