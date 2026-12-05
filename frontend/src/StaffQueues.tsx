import { useState } from "react";
import { Check, ShieldCheck, X } from "lucide-react";
import { apiRequest } from "./api";
import type { Session } from "./types";

export type StaffTicket = {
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
  suggestions?: { team: string; confidence: number }[];
  is_urgent?: boolean;
};

export type Approval = {
  id: number;
  ticket_id: number;
  employee_name: string;
  ticket_title: string;
  action_type: string;
  status: string;
  decision_note: string | null;
  context_summary?: string | null;
  authority?: string | null;
};

type QueueRole = "triage_agent" | "resolver" | "approver";
type Props = {
  role: QueueRole;
  session: Session;
  tickets: StaffTicket[];
  approvals: Approval[];
  busy: boolean;
  error: string;
  onAction: (action: () => Promise<unknown>, success: string) => void;
  onApprovalDecision: (id: number, decision: "approve" | "reject") => void;
  capacity?: { used_minutes: number; capacity_minutes: number; overflow_count: number } | null;
};

const TEAMS = [
  "Network Access", "Identity and Access", "Endpoint Support", "Software Packaging",
  "Security Operations", "HR Systems", "Finance Apps",
];

export default function StaffQueues({
  role,
  session,
  tickets,
  approvals,
  busy,
  error,
  onAction,
  onApprovalDecision,
  capacity,
}: Props) {
  const [destinations, setDestinations] = useState<Record<number, string>>({});
  const [resolutionCodes, setResolutionCodes] = useState<Record<number, string>>({});
  const [resolverActions, setResolverActions] = useState<Record<number, string>>({});
  const [handoffReasons, setHandoffReasons] = useState<Record<number, string>>({});
  const [consultReasons, setConsultReasons] = useState<Record<number, string>>({});

  if (role === "triage_agent") {
    return (
      <div className="space-y-3">
        {capacity && <div className="rounded-lg border border-[#dce3dc] bg-[#f7faf7] p-3 text-sm"><p className="font-medium">Weekly triage capacity</p><p className="mt-1 text-xs text-[#647168]">{capacity.used_minutes} / {capacity.capacity_minutes} minutes used · {capacity.overflow_count} overflow tickets</p><div className="mt-2 h-2 rounded bg-[#dce3dc]"><div className="h-2 rounded bg-[#477b64]" style={{ width: `${Math.min(100, capacity.used_minutes / Math.max(1, capacity.capacity_minutes) * 100)}%` }} /></div></div>}
        {!tickets.length && !error && <p className="rounded-lg bg-[#f3f5f2] p-4 text-sm text-[#69756c]">No tickets are waiting for human triage.</p>}
        {tickets.map((ticket) => (
          <article key={ticket.id} className="rounded-lg border border-[#dce3dc] p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div><p className="text-xs text-[#778078]">Ticket #{ticket.id} · {ticket.category} · {ticket.experiment_arm}</p><h3 className="mt-1 font-semibold">{ticket.title}</h3>{ticket.is_urgent && <p className="mt-1 text-xs font-semibold text-[#a33f35]">Urgent / outage</p>}</div>
              <span className={`rounded-full px-2 py-1 text-xs ${ticket.first_touch_alert ? "bg-[#fbefed] text-[#a33f35]" : "bg-[#f3f5f2] text-[#526158]"}`}>
                {ticket.first_touch_alert ? "First-touch overdue" : `${Math.floor(ticket.age_minutes / 60)}h ${ticket.age_minutes % 60}m in queue`}
              </span>
            </div>
            {ticket.stuck_level && <p className={`mt-2 text-xs font-semibold ${ticket.stuck_level === "escalate" ? "text-[#a33f35]" : "text-[#8a5b1d]"}`}>
              {ticket.stuck_level === "escalate" ? "Escalate" : "Stuck"} · {ticket.stuck_duration_hours}h open (P75 {ticket.stuck_p75_hours}h / P90 {ticket.stuck_p90_hours}h)
            </p>}
            <p className="mt-3 text-sm text-[#647168]">{ticket.description}</p>
            {ticket.suggestions?.length ? <p className="mt-2 text-xs text-[#778078]">Top suggestions: {ticket.suggestions.map((item) => `${item.team} (${(item.confidence * 100).toFixed(0)}%)`).join(" · ")}</p> : null}
            <div className="mt-4 flex flex-wrap items-center gap-2">
              <button type="button" disabled={busy || Boolean(ticket.first_touch_at)} onClick={() => onAction(
                () => apiRequest(`/staff/triage/tickets/${ticket.id}/first-touch`, { method: "POST" }, session.access_token),
                `First touch recorded for ticket #${ticket.id}.`,
              )} className="h-9 rounded-md border border-[#d6ded7] px-3 text-sm font-medium text-[#38443b] disabled:opacity-50">{ticket.first_touch_at ? "First touch recorded" : "Mark first touch"}</button>
              <select aria-label={`Team for ticket ${ticket.id}`} value={destinations[ticket.id] ?? TEAMS[0]} onChange={(event) => setDestinations({ ...destinations, [ticket.id]: event.target.value })} className="h-9 rounded-md border border-[#d6ded7] bg-white px-2 text-sm">
                {TEAMS.map((team) => <option key={team}>{team}</option>)}
              </select>
              <button type="button" disabled={busy} onClick={() => onAction(
                () => apiRequest(`/staff/triage/tickets/${ticket.id}/route`, { method: "POST", body: JSON.stringify({ team: destinations[ticket.id] ?? TEAMS[0] }) }, session.access_token),
                `Ticket #${ticket.id} assigned to a resolver team.`,
              )} className="h-9 rounded-md bg-[#174c3d] px-3 text-sm font-medium text-white disabled:opacity-50">Assign team</button>
            </div>
          </article>
        ))}
      </div>
    );
  }

  if (role === "resolver") {
    return (
      <div className="space-y-3">
        {!tickets.length && !error && <p className="rounded-lg bg-[#f3f5f2] p-4 text-sm text-[#69756c]">No open tickets are assigned to your team.</p>}
        {tickets.map((ticket) => (
          <article key={ticket.id} className="rounded-lg border border-[#dce3dc] p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div><p className="text-xs text-[#778078]">Ticket #{ticket.id} · {ticket.category} · {ticket.employee_name}</p><h3 className="mt-1 font-semibold">{ticket.title}</h3>{ticket.is_urgent && <p className="mt-1 text-xs font-semibold text-[#a33f35]">Urgent / outage</p>}</div>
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
                <button type="button" disabled={busy} onClick={() => onAction(
                  () => apiRequest(`/staff/resolver/tickets/${ticket.id}/reroute`, { method: "POST", body: JSON.stringify({ team: destinations[ticket.id] ?? TEAMS[0], note: "Resolver confirmed routing correction." }) }, session.access_token),
                  `Ticket #${ticket.id} re-routed.`,
                )} className="h-9 rounded-md border border-[#d6ded7] px-3 text-sm font-medium">Re-route flagged ticket</button>
              </div>
            )}
            <div className="mt-3 flex flex-wrap items-center gap-2">
              {ticket.status === "assigned" && <button type="button" disabled={busy} onClick={() => onAction(
                () => apiRequest(`/staff/resolver/tickets/${ticket.id}/start`, { method: "POST" }, session.access_token),
                `Work started on ticket #${ticket.id}.`,
              )} className="h-9 rounded-md bg-[#174c3d] px-3 text-sm font-medium text-white">Start work</button>}
              {ticket.status === "in_progress" && !ticket.approval_status && ticket.action_type !== "standard_support" && <button type="button" disabled={busy} onClick={() => onAction(
                () => apiRequest(`/staff/resolver/tickets/${ticket.id}/request-approval`, { method: "POST" }, session.access_token),
                `Human approval requested for ticket #${ticket.id}.`,
              )} className="h-9 rounded-md border border-[#d6ded7] px-3 text-sm font-medium">Request human approval</button>}
              <select aria-label={`Next action for ticket ${ticket.id}`} value={resolverActions[ticket.id] ?? "close"} onChange={(event) => setResolverActions({ ...resolverActions, [ticket.id]: event.target.value })} className="h-9 rounded-md border border-[#d6ded7] bg-white px-2 text-sm">
                <option value="close">Close ticket</option><option value="handoff">Wrong team? Hand off</option><option value="consult">Log consult</option>
              </select>
              {resolverActions[ticket.id] === "consult" ? <>
                <select aria-label={`Consult team for ticket ${ticket.id}`} value={destinations[ticket.id] ?? TEAMS.find((team) => team !== ticket.assigned_team) ?? TEAMS[0]} onChange={(event) => setDestinations({ ...destinations, [ticket.id]: event.target.value })} className="h-9 rounded-md border border-[#d6ded7] bg-white px-2 text-sm">
                  {TEAMS.filter((team) => team !== ticket.assigned_team).map((team) => <option key={team}>{team}</option>)}
                </select>
                <input aria-label={`Consult note for ticket ${ticket.id}`} required minLength={3} maxLength={500} value={consultReasons[ticket.id] ?? ""} onChange={(event) => setConsultReasons({ ...consultReasons, [ticket.id]: event.target.value })} placeholder="Why consult this team?" className="h-9 min-w-48 rounded-md border border-[#d6ded7] px-2 text-sm" />
                <button type="button" disabled={busy || (consultReasons[ticket.id] ?? "").trim().length < 3} onClick={() => onAction(
                  () => apiRequest(`/staff/resolver/tickets/${ticket.id}/consult`, { method: "POST", body: JSON.stringify({ team: destinations[ticket.id] ?? TEAMS.find((team) => team !== ticket.assigned_team) ?? TEAMS[0], note: consultReasons[ticket.id] }) }, session.access_token),
                  `Ticket #${ticket.id} consult logged; owner remains unchanged.`,
                )} className="h-9 rounded-md border border-[#174c3d] px-3 text-sm font-medium">Log consult</button>
              </> : resolverActions[ticket.id] === "handoff" ? <>
                <select aria-label={`Handoff team for ticket ${ticket.id}`} value={destinations[ticket.id] ?? TEAMS.find((team) => team !== ticket.assigned_team) ?? TEAMS[0]} onChange={(event) => setDestinations({ ...destinations, [ticket.id]: event.target.value })} className="h-9 rounded-md border border-[#d6ded7] bg-white px-2 text-sm">
                  {TEAMS.filter((team) => team !== ticket.assigned_team).map((team) => <option key={team}>{team}</option>)}
                </select>
                <input aria-label={`Handoff reason for ticket ${ticket.id}`} required minLength={3} maxLength={500} value={handoffReasons[ticket.id] ?? ""} onChange={(event) => setHandoffReasons({ ...handoffReasons, [ticket.id]: event.target.value })} placeholder="Why is this the wrong team?" className="h-9 min-w-48 rounded-md border border-[#d6ded7] px-2 text-sm" />
                <button type="button" disabled={busy || (handoffReasons[ticket.id] ?? "").trim().length < 3} onClick={() => onAction(
                  () => apiRequest(`/staff/resolver/tickets/${ticket.id}/handoff`, { method: "POST", body: JSON.stringify({ team: destinations[ticket.id] ?? TEAMS.find((team) => team !== ticket.assigned_team) ?? TEAMS[0], reason: handoffReasons[ticket.id] }) }, session.access_token),
                  `Ticket #${ticket.id} handed off to another team.`,
                )} className="h-9 rounded-md bg-[#174c3d] px-3 text-sm font-medium text-white disabled:opacity-50">Hand off</button>
              </> : <>
                <select aria-label={`Resolution code for ticket ${ticket.id}`} value={resolutionCodes[ticket.id] ?? "fixed"} onChange={(event) => setResolutionCodes({ ...resolutionCodes, [ticket.id]: event.target.value })} className="h-9 rounded-md border border-[#d6ded7] bg-white px-2 text-sm">
                  <option value="fixed">Fixed</option><option value="workaround">Workaround</option><option value="not_reproducible">Not reproducible</option><option value="duplicate">Duplicate</option><option value="other">Other</option>
                </select>
                {ticket.approval_status === "pending" && <p className="w-full text-xs text-[#8a5b1d]">Close is blocked until a human approver decides.</p>}
                <button type="button" disabled={busy || ticket.approval_status === "pending"} onClick={() => onAction(
                  () => apiRequest(`/staff/resolver/tickets/${ticket.id}/close`, { method: "POST", body: JSON.stringify({ resolution_code: resolutionCodes[ticket.id] ?? "fixed", note: "Resolver recorded the resolution." }) }, session.access_token),
                  `Ticket #${ticket.id} closed by ${ticket.assigned_team ?? "the resolver team"}.`,
                )} className="h-9 rounded-md border border-[#d6ded7] px-3 text-sm font-medium text-[#38443b]">Close ticket</button>
              </>}
            </div>
          </article>
        ))}
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex items-start gap-2 rounded-lg bg-[#fff7e9] p-3 text-sm text-[#745321]"><ShieldCheck size={17} className="mt-0.5 shrink-0" /><p>Approve or reject the request only. This application never provisions access.</p></div>
      {!approvals.length && !error && <p className="rounded-lg bg-[#f3f5f2] p-4 text-sm text-[#69756c]">No approval requests are waiting.</p>}
      {approvals.map((approval) => (
        <article key={approval.id} className="rounded-lg border border-[#dce3dc] p-4">
          <p className="text-xs text-[#778078]">Approval #{approval.id} · Ticket #{approval.ticket_id} · {approval.employee_name}</p>
          <h3 className="mt-1 font-semibold">{approval.ticket_title}</h3>
          <p className="mt-2 text-sm text-[#647168]">Action: {approval.action_type.replaceAll("_", " ")} · Status: {approval.status}</p>
          <p className="mt-2 rounded-md bg-[#f7faf7] p-2 text-xs text-[#526158]">Authority: {approval.authority ?? "not assigned"} · {approval.context_summary ?? "No context provided"}</p>
          {approval.status === "pending" ? <div className="mt-4 flex gap-2">
            <button type="button" disabled={busy} onClick={() => onApprovalDecision(approval.id, "approve")} className="flex h-9 items-center gap-2 rounded-md bg-[#174c3d] px-3 text-sm font-medium text-white"><Check size={15} />Approve</button>
            <button type="button" disabled={busy} onClick={() => onApprovalDecision(approval.id, "reject")} className="flex h-9 items-center gap-2 rounded-md border border-[#d6ded7] px-3 text-sm font-medium"><X size={15} />Reject</button>
          </div> : <p className="mt-2 text-xs text-[#778078]">{approval.decision_note}</p>}
        </article>
      ))}
    </div>
  );
}
