import { useEffect, useState } from "react";
import { Check, RefreshCw, ShieldCheck, X } from "lucide-react";
import AnalystAdminPanel, { type AuditEvent, type Decision, type ShadowReport, type StuckThresholds, type Summary, type Thresholds } from "./AnalystAdminPanel";

type StaffSession = {
  access_token: string;
  user: { display_name: string; role: string; team?: string | null };
};

type StaffTicket = {
  id: number;
  employee_name: string;
  category: string;
  title: string;
  description: string;
  status: string;
  assigned_team: string | null;
  first_resolver_team: string | null;
  closing_team: string | null;
  experiment_arm: string;
  confidence: number | null;
  confidence_band: string | null;
  approval_status: string | null;
  action_type: string | null;
  age_minutes: number;
  first_touch_at: string | null;
  first_touch_alert: boolean;
  stuck_level: "flag" | "escalate" | null;
  stuck_duration_hours: number | null;
  stuck_p75_hours: number | null;
  stuck_p90_hours: number | null;
};

type Approval = {
  id: number;
  ticket_id: number;
  employee_name: string;
  ticket_title: string;
  action_type: string;
  status: string;
  decision_note: string | null;
};

const TEAMS = [
  "Network Access", "Identity and Access", "Endpoint Support", "Software Packaging",
  "Security Operations", "HR Systems", "Finance Apps",
];

async function apiRequest<T>(session: StaffSession, path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      Authorization: `Bearer ${session.access_token}`,
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail ?? "The requested operation failed.");
  return data as T;
}

export default function StaffWorkspace({ session, onSignOut }: { session: StaffSession; onSignOut: () => void }) {
  const role = session.user.role;
  const [tickets, setTickets] = useState<StaffTicket[]>([]);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [decision, setDecision] = useState<Decision | null>(null);
  const [shadowReport, setShadowReport] = useState<ShadowReport | null>(null);
  const [thresholds, setThresholds] = useState<Thresholds | null>(null);
  const [stuckThresholds, setStuckThresholds] = useState<StuckThresholds | null>(null);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [destinations, setDestinations] = useState<Record<number, string>>({});
  const [resolutionCodes, setResolutionCodes] = useState<Record<number, string>>({});
  const [resolverActions, setResolverActions] = useState<Record<number, string>>({});
  const [handoffReasons, setHandoffReasons] = useState<Record<number, string>>({});
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let active = true;
    async function loadWorkspace() {
      setError("");
      try {
        if (role === "triage_agent") {
          const data = await apiRequest<StaffTicket[]>(session, "/staff/triage/queue");
          if (active) setTickets(data);
        } else if (role === "resolver") {
          const data = await apiRequest<StaffTicket[]>(session, "/staff/resolver/queue");
          if (active) setTickets(data);
        } else if (role === "approver") {
          const data = await apiRequest<Approval[]>(session, "/approvals");
          if (active) setApprovals(data);
        } else if (role === "analyst") {
          const [data, report, pilotDecision] = await Promise.all([
            apiRequest<Summary>(session, "/analytics/summary"),
            apiRequest<ShadowReport>(session, "/analytics/shadow-report"),
            apiRequest<Decision>(session, "/analytics/decision"),
          ]);
          if (active) {
            setSummary(data);
            setShadowReport(report);
            setDecision(pilotDecision);
          }
        } else if (role === "admin") {
          const [metrics, settings, stuckSettings, events, report, pilotDecision] = await Promise.all([
            apiRequest<Summary>(session, "/analytics/summary"),
            apiRequest<Thresholds>(session, "/admin/thresholds"),
            apiRequest<StuckThresholds>(session, "/admin/stuck-thresholds"),
            apiRequest<AuditEvent[]>(session, "/admin/audit"),
            apiRequest<ShadowReport>(session, "/analytics/shadow-report"),
            apiRequest<Decision>(session, "/analytics/decision"),
          ]);
          if (active) {
            setSummary(metrics);
            setThresholds(settings);
            setStuckThresholds(stuckSettings);
            setAuditEvents(events);
            setShadowReport(report);
            setDecision(pilotDecision);
          }
        }
      } catch (reason) {
        if (active) setError(reason instanceof Error ? reason.message : "Unable to load this workspace.");
      }
    }
    void loadWorkspace();
    const timer = window.setInterval(() => setReload((value) => value + 1), 30000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [role, session, reload]);

  async function perform(action: () => Promise<unknown>, success: string) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await action();
      setMessage(success);
      setReload((value) => value + 1);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The requested operation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function decideApproval(approvalId: number, decision: "approve" | "reject") {
    const note = decision === "approve" ? "Approved by human approver." : "Rejected by human approver.";
    await perform(
      () => apiRequest(session, `/approvals/${approvalId}/decision`, {
        method: "POST", body: JSON.stringify({ decision, note }),
      }),
      `Approval ${decision === "approve" ? "recorded" : "rejected"}. No access was provisioned by this application.`,
    );
  }

  async function saveThresholds() {
    if (!thresholds) return;
    await perform(
      async () => {
        const saved = await apiRequest<Thresholds>(session, "/admin/thresholds", {
          method: "PUT", body: JSON.stringify(thresholds),
        });
        setThresholds(saved);
      },
      "Routing thresholds saved and recorded in the audit log.",
    );
  }

  async function saveStuckThresholds() {
    if (!stuckThresholds) return;
    await perform(
      async () => {
        const saved = await apiRequest<StuckThresholds>(session, "/admin/stuck-thresholds", {
          method: "PUT",
          body: JSON.stringify({
            p75_override_hours: stuckThresholds.p75_override_hours,
            p90_override_hours: stuckThresholds.p90_override_hours,
          }),
        });
        setStuckThresholds(saved);
      },
      "Stuck-ticket thresholds saved and recorded in the audit log.",
    );
  }

  const title = role === "triage_agent" ? "Triage queue"
    : role === "resolver" ? "Resolver team queue"
      : role === "approver" ? "Approval lane"
        : role === "analyst" ? "Pilot analysis" : "Administration";

  return (
    <section className="w-full max-w-3xl justify-self-center rounded-2xl border border-[#dce3dc] bg-white p-6 shadow-[0_20px_60px_-45px_rgba(29,66,47,0.5)] sm:p-8">
      <header className="mb-6 flex items-start justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-[#477b64]">{role.replaceAll("_", " ")} workspace</p>
          <h2 className="mt-1 text-2xl font-semibold tracking-tight">{title}</h2>
          <p className="mt-1 text-sm text-[#69756c]">{session.user.display_name}{session.user.team ? ` · ${session.user.team}` : ""}</p>
        </div>
        <div className="flex gap-2">
          <button type="button" title="Refresh workspace" aria-label="Refresh workspace" onClick={() => setReload((value) => value + 1)} className="grid size-9 place-items-center rounded-lg border border-[#d6ded7] text-[#526158] hover:bg-[#f3f5f2]"><RefreshCw size={16} /></button>
          <button type="button" onClick={onSignOut} className="h-9 rounded-lg border border-[#d6ded7] px-3 text-sm font-medium text-[#526158] hover:bg-[#f3f5f2]">Sign out</button>
        </div>
      </header>

      {error && <p role="alert" className="mb-4 rounded-lg bg-[#fbefed] px-3 py-2 text-sm text-[#a33f35]">{error}</p>}
      {message && <p role="status" className="mb-4 rounded-lg bg-[#edf3ee] px-3 py-2 text-sm text-[#245640]">{message}</p>}

      {role === "triage_agent" && (
        <div className="space-y-3">
          {!tickets.length && !error && <p className="rounded-lg bg-[#f3f5f2] p-4 text-sm text-[#69756c]">No tickets are waiting for human triage.</p>}
          {tickets.map((ticket) => (
            <article key={ticket.id} className="rounded-lg border border-[#dce3dc] p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div><p className="text-xs text-[#778078]">Ticket #{ticket.id} · {ticket.category} · {ticket.experiment_arm}</p><h3 className="mt-1 font-semibold">{ticket.title}</h3></div>
                <span className={`rounded-full px-2 py-1 text-xs ${ticket.first_touch_alert ? "bg-[#fbefed] text-[#a33f35]" : "bg-[#f3f5f2] text-[#526158]"}`}>
                  {ticket.first_touch_alert ? "First-touch overdue" : `${Math.floor(ticket.age_minutes / 60)}h ${ticket.age_minutes % 60}m in queue`}
                </span>
              </div>
              {ticket.stuck_level && <p className={`mt-2 text-xs font-semibold ${ticket.stuck_level === "escalate" ? "text-[#a33f35]" : "text-[#8a5b1d]"}`}>
                {ticket.stuck_level === "escalate" ? "Escalate" : "Stuck"} · {ticket.stuck_duration_hours}h open (P75 {ticket.stuck_p75_hours}h / P90 {ticket.stuck_p90_hours}h)
              </p>}
              <p className="mt-3 text-sm text-[#647168]">{ticket.description}</p>
              <div className="mt-4 flex flex-wrap items-center gap-2">
                <button disabled={busy || Boolean(ticket.first_touch_at)} onClick={() => void perform(
                  () => apiRequest(session, `/staff/triage/tickets/${ticket.id}/first-touch`, { method: "POST" }),
                  `First touch recorded for ticket #${ticket.id}.`,
                )} className="h-9 rounded-md border border-[#d6ded7] px-3 text-sm font-medium text-[#38443b] disabled:opacity-50">{ticket.first_touch_at ? "First touch recorded" : "Mark first touch"}</button>
                <select aria-label={`Team for ticket ${ticket.id}`} value={destinations[ticket.id] ?? TEAMS[0]} onChange={(event) => setDestinations({ ...destinations, [ticket.id]: event.target.value })} className="h-9 rounded-md border border-[#d6ded7] bg-white px-2 text-sm">
                  {TEAMS.map((team) => <option key={team}>{team}</option>)}
                </select>
                <button disabled={busy} onClick={() => void perform(
                  () => apiRequest(session, `/staff/triage/tickets/${ticket.id}/route`, { method: "POST", body: JSON.stringify({ team: destinations[ticket.id] ?? TEAMS[0] }) }),
                  `Ticket #${ticket.id} assigned to a resolver team.`,
                )} className="h-9 rounded-md bg-[#174c3d] px-3 text-sm font-medium text-white disabled:opacity-50">Assign team</button>
              </div>
            </article>
          ))}
        </div>
      )}

      {role === "resolver" && (
        <div className="space-y-3">
          {!tickets.length && !error && <p className="rounded-lg bg-[#f3f5f2] p-4 text-sm text-[#69756c]">No open tickets are assigned to your team.</p>}
          {tickets.map((ticket) => (
            <article key={ticket.id} className="rounded-lg border border-[#dce3dc] p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div><p className="text-xs text-[#778078]">Ticket #{ticket.id} · {ticket.category} · {ticket.employee_name}</p><h3 className="mt-1 font-semibold">{ticket.title}</h3></div>
                <span className="rounded-full bg-[#edf3ee] px-2 py-1 text-xs font-medium capitalize text-[#245640]">{ticket.status}</span>
              </div>
              <p className="mt-3 text-sm text-[#647168]">{ticket.description}</p>
              {ticket.stuck_level && <p className={`mt-2 text-xs font-semibold ${ticket.stuck_level === "escalate" ? "text-[#a33f35]" : "text-[#8a5b1d]"}`}>
                {ticket.stuck_level === "escalate" ? "Escalate" : "Stuck"} · {ticket.stuck_duration_hours}h open (P75 {ticket.stuck_p75_hours}h / P90 {ticket.stuck_p90_hours}h)
              </p>}
              <p className="mt-2 text-xs text-[#778078]">Team: {ticket.assigned_team ?? "Unassigned"} · Confidence band: {ticket.confidence_band ?? "not available"}{ticket.approval_status ? ` · Approval: ${ticket.approval_status}` : ""}</p>
              {ticket.confidence_band === "medium" && (
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <select aria-label={`New team for ticket ${ticket.id}`} value={destinations[ticket.id] ?? TEAMS[0]} onChange={(event) => setDestinations({ ...destinations, [ticket.id]: event.target.value })} className="h-9 rounded-md border border-[#d6ded7] bg-white px-2 text-sm">{TEAMS.map((team) => <option key={team}>{team}</option>)}</select>
                  <button disabled={busy} onClick={() => void perform(
                    () => apiRequest(session, `/staff/resolver/tickets/${ticket.id}/reroute`, { method: "POST", body: JSON.stringify({ team: destinations[ticket.id] ?? TEAMS[0], note: "Resolver confirmed routing correction." }) }),
                    `Ticket #${ticket.id} re-routed.`,
                  )} className="h-9 rounded-md border border-[#d6ded7] px-3 text-sm font-medium">Re-route flagged ticket</button>
                </div>
              )}
              <div className="mt-3 flex flex-wrap items-center gap-2">
                {ticket.status === "assigned" && <button disabled={busy} onClick={() => void perform(
                  () => apiRequest(session, `/staff/resolver/tickets/${ticket.id}/start`, { method: "POST" }),
                  `Work started on ticket #${ticket.id}.`,
                )} className="h-9 rounded-md bg-[#174c3d] px-3 text-sm font-medium text-white">Start work</button>}
                {ticket.experiment_arm === "control" && ticket.status === "in_progress" && !ticket.approval_status && ticket.action_type !== "standard_support" && <button disabled={busy} onClick={() => void perform(
                  () => apiRequest(session, `/staff/resolver/tickets/${ticket.id}/request-approval`, { method: "POST" }),
                  `Human approval requested for ticket #${ticket.id}.`,
                )} className="h-9 rounded-md border border-[#d6ded7] px-3 text-sm font-medium">Request human approval</button>}
                <select aria-label={`Next action for ticket ${ticket.id}`} value={resolverActions[ticket.id] ?? "close"} onChange={(event) => setResolverActions({ ...resolverActions, [ticket.id]: event.target.value })} className="h-9 rounded-md border border-[#d6ded7] bg-white px-2 text-sm">
                  <option value="close">Close ticket</option><option value="handoff">Wrong team? Hand off</option>
                </select>
                {resolverActions[ticket.id] === "handoff" ? <>
                  <select aria-label={`Handoff team for ticket ${ticket.id}`} value={destinations[ticket.id] ?? TEAMS.find((team) => team !== ticket.assigned_team) ?? TEAMS[0]} onChange={(event) => setDestinations({ ...destinations, [ticket.id]: event.target.value })} className="h-9 rounded-md border border-[#d6ded7] bg-white px-2 text-sm">
                    {TEAMS.filter((team) => team !== ticket.assigned_team).map((team) => <option key={team}>{team}</option>)}
                  </select>
                  <input aria-label={`Handoff reason for ticket ${ticket.id}`} required minLength={3} maxLength={500} value={handoffReasons[ticket.id] ?? ""} onChange={(event) => setHandoffReasons({ ...handoffReasons, [ticket.id]: event.target.value })} placeholder="Why is this the wrong team?" className="h-9 min-w-48 rounded-md border border-[#d6ded7] px-2 text-sm" />
                  <button disabled={busy || (handoffReasons[ticket.id] ?? "").trim().length < 3} onClick={() => void perform(
                    () => apiRequest(session, `/staff/resolver/tickets/${ticket.id}/handoff`, { method: "POST", body: JSON.stringify({ team: destinations[ticket.id] ?? TEAMS.find((team) => team !== ticket.assigned_team) ?? TEAMS[0], reason: handoffReasons[ticket.id] }) }),
                    `Ticket #${ticket.id} handed off to another team.`,
                  )} className="h-9 rounded-md bg-[#174c3d] px-3 text-sm font-medium text-white disabled:opacity-50">Hand off</button>
                </> : <>
                  <select aria-label={`Resolution code for ticket ${ticket.id}`} value={resolutionCodes[ticket.id] ?? "fixed"} onChange={(event) => setResolutionCodes({ ...resolutionCodes, [ticket.id]: event.target.value })} className="h-9 rounded-md border border-[#d6ded7] bg-white px-2 text-sm">
                    <option value="fixed">Fixed</option><option value="workaround">Workaround</option><option value="not_reproducible">Not reproducible</option><option value="duplicate">Duplicate</option><option value="other">Other</option>
                  </select>
                {ticket.approval_status === "pending" && <p className="w-full text-xs text-[#8a5b1d]">Close is blocked until a human approver decides.</p>}
                <button disabled={busy || ticket.approval_status === "pending"} onClick={() => void perform(
                  () => apiRequest(session, `/staff/resolver/tickets/${ticket.id}/close`, { method: "POST", body: JSON.stringify({ resolution_code: resolutionCodes[ticket.id] ?? "fixed", note: "Resolver recorded the resolution." }) }),
                  `Ticket #${ticket.id} closed by ${ticket.assigned_team ?? "the resolver team"}.`,
                )} className="h-9 rounded-md border border-[#d6ded7] px-3 text-sm font-medium text-[#38443b]">Close ticket</button>
                </>}
              </div>
            </article>
          ))}
        </div>
      )}

      {role === "approver" && (
        <div className="space-y-3">
          <div className="flex items-start gap-2 rounded-lg bg-[#fff7e9] p-3 text-sm text-[#745321]"><ShieldCheck size={17} className="mt-0.5 shrink-0" /><p>Approve or reject the request only. This application never provisions access.</p></div>
          {!approvals.length && !error && <p className="rounded-lg bg-[#f3f5f2] p-4 text-sm text-[#69756c]">No approval requests are waiting.</p>}
          {approvals.map((approval) => (
            <article key={approval.id} className="rounded-lg border border-[#dce3dc] p-4">
              <p className="text-xs text-[#778078]">Approval #{approval.id} · Ticket #{approval.ticket_id} · {approval.employee_name}</p>
              <h3 className="mt-1 font-semibold">{approval.ticket_title}</h3>
              <p className="mt-2 text-sm text-[#647168]">Action: {approval.action_type.replaceAll("_", " ")} · Status: {approval.status}</p>
              {approval.status === "pending" ? <div className="mt-4 flex gap-2">
                <button disabled={busy} onClick={() => void decideApproval(approval.id, "approve")} className="flex h-9 items-center gap-2 rounded-md bg-[#174c3d] px-3 text-sm font-medium text-white"><Check size={15} />Approve</button>
                <button disabled={busy} onClick={() => void decideApproval(approval.id, "reject")} className="flex h-9 items-center gap-2 rounded-md border border-[#d6ded7] px-3 text-sm font-medium"><X size={15} />Reject</button>
              </div> : <p className="mt-2 text-xs text-[#778078]">{approval.decision_note}</p>}
            </article>
          ))}
        </div>
      )}

      {(role === "analyst" || role === "admin") && (
        <AnalystAdminPanel
          role={role}
          summary={summary}
          shadowReport={shadowReport}
          decision={decision}
          thresholds={thresholds}
          auditEvents={auditEvents}
          busy={busy}
          onThresholdChange={setThresholds}
          onSaveThresholds={() => void saveThresholds()}
          stuckThresholds={stuckThresholds}
          onStuckThresholdChange={setStuckThresholds}
          onSaveStuckThresholds={() => void saveStuckThresholds()}
        />
      )}
    </section>
  );
}