import { ArrowRight, Briefcase, CheckCircle2, Inbox, MailCheck, RefreshCw, Sparkles, Star, UserRound } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Alert, Badge, Button, Card, PageHeader, ScoreRing, Spinner, categoryTone } from "../components/ui";
import { useApiMutation, useApiQuery } from "../hooks/useApi";
import { api } from "../services/api";
import { ARRANGEMENT, label, timeAgo } from "../services/format";
import type { DashboardStats, Profile } from "../types";

function Stat({ label: name, value, icon, to, hint }: { label: string; value: ReactNode; icon: ReactNode; to?: string; hint?: string }) {
  const body = (
    <div className="flex items-center gap-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition hover:border-brand-200">
      <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-brand-50 text-brand-600">{icon}</span>
      <div>
        <div className="text-2xl font-semibold text-slate-900">{value}</div>
        <div className="text-xs text-slate-500">{name}{hint && <span className="text-slate-400"> · {hint}</span>}</div>
      </div>
    </div>
  );
  return to ? <Link to={to}>{body}</Link> : body;
}

function Timeline({ data }: { data: DashboardStats["timeline"] }) {
  const max = Math.max(1, ...data.map((d) => d.discovered + d.applied));
  return (
    <div>
      <div className="flex h-36 items-end gap-1.5" role="img" aria-label="Jobs discovered and applications sent over the last 14 days">
        {data.map((d) => (
          <div key={d.date} className="group relative flex flex-1 flex-col justify-end gap-px" style={{ height: "100%" }}>
            <div className="rounded-t bg-brand-500/80" style={{ height: `${(d.discovered / max) * 100}%` }} />
            {d.applied > 0 && <div className="bg-emerald-500" style={{ height: `${(d.applied / max) * 100}%` }} />}
            <div className="pointer-events-none absolute bottom-full left-1/2 z-10 mb-1 hidden -translate-x-1/2 whitespace-nowrap rounded bg-slate-800 px-2 py-1 text-xs text-white group-hover:block">
              {new Date(d.date).toLocaleDateString(undefined, { month: "short", day: "numeric" })}: {d.discovered} found, {d.applied} sent
            </div>
          </div>
        ))}
      </div>
      <div className="mt-2 flex justify-between text-xs text-slate-400">
        <span>{new Date(data[0]?.date).toLocaleDateString(undefined, { month: "short", day: "numeric" })}</span>
        <span className="flex gap-3"><span className="flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-brand-500" />Discovered</span><span className="flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-emerald-500" />Sent</span></span>
        <span>Today</span>
      </div>
    </div>
  );
}

export default function Dashboard() {
  const { data: stats, isLoading } = useApiQuery<DashboardStats>(["stats"], "/dashboard/stats");
  const { data: profile, error: profileError } = useApiQuery<Profile>(["profile"], "/profile");
  const discover = useApiMutation(() => api.post<{ mode: string; created?: number; new_matches?: number }>("/discovery/run"), {
    invalidate: [["stats"], ["jobs"], ["applications"], ["notifications"]],
    success: (r) => r.mode === "queued" ? "Discovery started in the background." : `Discovery finished: ${r.created ?? 0} new jobs, ${r.new_matches ?? 0} new matches.`,
  });

  if (isLoading || !stats) return <Spinner />;
  const noProfile = profileError?.status === 404 || (profile && profile.skills.length === 0);

  return (
    <>
      <PageHeader title="Dashboard" description="Your job search at a glance."
        actions={<Button onClick={() => discover.mutate(undefined)} loading={discover.isPending}><RefreshCw className="h-4 w-4" />Find new jobs</Button>} />
      {noProfile && (
        <div className="mb-6"><Alert tone="amber">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span><strong>Start here:</strong> upload your CV so jobs can be matched to your real skills.</span>
            <Link to="/profile"><Button size="sm"><UserRound className="h-4 w-4" />Upload CV</Button></Link>
          </div>
        </Alert></div>
      )}
      {profile && !profile.reviewed && !noProfile && (
        <div className="mb-6"><Alert>Please <Link to="/profile" className="font-medium underline">review the profile extracted from your CV</Link>. Applications are written only from what it contains.</Alert></div>
      )}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Jobs found" hint={`${stats.new_this_week} this week`} value={stats.total_jobs} icon={<Briefcase className="h-5 w-5" />} to="/jobs" />
        <Stat label="Excellent matches" hint={`${stats.good_matches} good`} value={stats.excellent_matches} icon={<Star className="h-5 w-5" />} to="/jobs?category=excellent" />
        <Stat label="Awaiting your approval" hint={`${stats.drafts} drafts`} value={stats.pending_approval} icon={<Inbox className="h-5 w-5" />} to="/applications?tab=pending_approval" />
        <Stat label="Applications sent" hint={`${Math.round(stats.response_rate * 100)}% response rate`} value={stats.applications_sent} icon={<MailCheck className="h-5 w-5" />} to="/applications?tab=sent" />
      </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2" title="Top matches" action={<Link to="/jobs" className="flex items-center gap-1 text-xs font-medium text-brand-700">All jobs<ArrowRight className="h-3.5 w-3.5" /></Link>}>
          {stats.top_matches.length === 0 ? <p className="text-sm text-slate-500">No eligible matches yet. Run a discovery or widen your preferences.</p> : (
            <ul className="-my-2 divide-y divide-slate-100">
              {stats.top_matches.map((m) => (
                <li key={m.job_id}>
                  <Link to={`/jobs/${m.job_id}`} className="flex items-center gap-3 py-2.5 hover:bg-slate-50">
                    <ScoreRing score={m.score} category={m.category} size={40} />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-slate-900">{m.title}</p>
                      <p className="truncate text-xs text-slate-500">{m.company} · {m.location || ARRANGEMENT[m.work_arrangement]}</p>
                    </div>
                    <Badge tone={categoryTone[m.category]}>{label(m.category)}</Badge>
                    <span className="hidden w-20 text-right text-xs text-slate-400 sm:block">{timeAgo(m.discovered_at)}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Pipeline">
          <dl className="space-y-3 text-sm">
            {([["Awaiting review", stats.awaiting_review, Sparkles], ["Pending approval", stats.pending_approval, Inbox], ["Sent", stats.applications_sent, MailCheck], ["Responses", stats.responses, CheckCircle2], ["Interviews", stats.interviews, Star], ["Offers", stats.offers, Star]] as const).map(([name, value, Icon]) => (
              <div key={name} className="flex items-center justify-between">
                <dt className="flex items-center gap-2 text-slate-600"><Icon className="h-4 w-4 text-slate-400" />{name}</dt>
                <dd className="font-semibold text-slate-900">{value}</dd>
              </div>
            ))}
          </dl>
          <div className="mt-5 border-t border-slate-100 pt-4">
            <p className="mb-2 text-xs font-medium text-slate-500">Matches by category</p>
            <div className="flex h-2.5 overflow-hidden rounded-full bg-slate-100">
              {(["excellent", "good", "potential", "low"] as const).map((c) => {
                const total = Object.values(stats.by_category).reduce((a, b) => a + b, 0) || 1;
                const color = { excellent: "bg-emerald-500", good: "bg-sky-500", potential: "bg-amber-400", low: "bg-rose-400" }[c];
                return <div key={c} className={color} style={{ width: `${((stats.by_category[c] ?? 0) / total) * 100}%` }} title={`${label(c)}: ${stats.by_category[c] ?? 0}`} />;
              })}
            </div>
            <div className="mt-2 grid grid-cols-2 gap-1 text-xs text-slate-500">
              {(["excellent", "good", "potential", "low"] as const).map((c) => <span key={c}>{label(c)}: <strong className="text-slate-700">{stats.by_category[c] ?? 0}</strong></span>)}
            </div>
          </div>
        </Card>
        <Card className="lg:col-span-3" title="Last 14 days"><Timeline data={stats.timeline} /></Card>
      </div>
    </>
  );
}
