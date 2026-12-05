import { useEffect, useState } from "react";
import { LogOut, RefreshCw, Send } from "lucide-react";
import { apiRequest } from "./api";
import type { Session } from "./types";

type PilotTicket = {
  id: number;
  category: string;
  title: string;
  status: string;
  status_message: string;
  experiment_arm: string;
  approval_status: string | null;
  assigned_team: string | null;
  confidence: number | null;
  confidence_band: string | null;
  parent_ticket_id: number | null;
  csat_score: number | null;
  reopened_at: string | null;
  is_urgent?: boolean;
  clarification_question?: string | null;
  clarifying_asked_at?: string | null;
};

type IntakeStart = { event_id: number; experiment_arm: string };

export default function EmployeePortal({
  session,
  onSignOut,
}: {
  session: Session;
  onSignOut: () => void;
}) {
  const [tickets, setTickets] = useState<PilotTicket[]>([]);
  const [ticketError, setTicketError] = useState("");
  const [ticketMessage, setTicketMessage] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [feedbackTicket, setFeedbackTicket] = useState<number | null>(null);
  const [category, setCategory] = useState("Other / unclear");
  const [intakeEventId, setIntakeEventId] = useState<number | null>(null);
  const [intakeError, setIntakeError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const [csatScores, setCsatScores] = useState<Record<number, number>>({});
  const [clarificationAnswers, setClarificationAnswers] = useState<Record<number, string>>({});
  const [clarifyingTicket, setClarifyingTicket] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    async function startIntake() {
      try {
        const event = await apiRequest<IntakeStart>("/intake/start", { method: "POST" }, session.access_token);
        if (event.experiment_arm !== session.user.experiment_arm) {
          throw new Error("The intake session does not match your assigned pilot arm.");
        }
        if (active) setIntakeEventId(event.event_id);
      } catch (reason) {
        if (active) setIntakeError(reason instanceof Error ? reason.message : "Could not start intake.");
      }
    }
    void startIntake();
    return () => { active = false; };
  }, [session]);

  useEffect(() => {
    let active = true;
    async function refreshTickets() {
      try {
        const data = await apiRequest<PilotTicket[]>("/tickets", {}, session.access_token);
        if (active) {
          setTickets(data);
          setTicketError("");
        }
      } catch (reason) {
        if (active) setTicketError(reason instanceof Error ? reason.message : "Could not load your tickets.");
      }
    }
    void refreshTickets();
    const timer = window.setInterval(() => void refreshTickets(), 15000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [session, refreshKey]);

  async function beginNextIntake() {
    const event = await apiRequest<IntakeStart>("/intake/start", { method: "POST" }, session.access_token);
    if (event.experiment_arm !== session.user.experiment_arm) {
      throw new Error("The intake session does not match your assigned pilot arm.");
    }
    setIntakeEventId(event.event_id);
    setIntakeError("");
  }

  async function handleTicketSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (intakeEventId === null) return;
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const isTreatment = session.user.experiment_arm === "treatment";
    const payload: Record<string, string | number | boolean> = {
      category,
      title: String(form.get("title") ?? ""),
      description: String(form.get("description") ?? ""),
      intake_event_id: intakeEventId,
    };
    const parentId = String(form.get("parent_ticket_id") ?? "").trim();
    if (parentId) payload.parent_ticket_id = Number(parentId);
    if (form.get("is_urgent") === "on") payload.is_urgent = true;
    if (isTreatment) {
      payload.need_answer = String(form.get("need_answer") ?? "");
      payload.affected_answer = String(form.get("affected_answer") ?? "");
      payload.blocked_answer = String(form.get("blocked_answer") ?? "");
      payload.access_request_confirmed = String(form.get("access_request_confirmed") ?? "");
      const deviceType = String(form.get("device_type") ?? "").trim();
      const osName = String(form.get("os_name") ?? "").trim();
      const vpnClientVersion = String(form.get("vpn_client_version") ?? "").trim();
      const vpnErrorText = String(form.get("vpn_error_text") ?? "").trim();
      if (deviceType) payload.device_type = deviceType;
      if (osName) payload.os_name = osName;
      if (vpnClientVersion) payload.vpn_client_version = vpnClientVersion;
      if (vpnErrorText) payload.vpn_error_text = vpnErrorText;
    }
    setSubmitting(true);
    setTicketError("");
    setTicketMessage("");
    try {
      const ticket = await apiRequest<PilotTicket>("/tickets", {
        method: "POST",
        body: JSON.stringify(payload),
      }, session.access_token);
      setTickets((current) => [ticket, ...current.filter((item) => item.id !== ticket.id)]);
      setTicketMessage(`Ticket #${ticket.id} was submitted.`);
      setCategory("Other / unclear");
      formElement.reset();
      setRefreshKey((key) => key + 1);
      setIntakeEventId(null);
      try {
        await beginNextIntake();
      } catch (reason) {
        setIntakeError(reason instanceof Error ? reason.message : "Your ticket was submitted, but a new intake could not be opened.");
      }

    } catch (reason) {
      setTicketError(reason instanceof Error ? reason.message : "Your ticket could not be submitted.");
    } finally {
      setSubmitting(false);
    }

  }

  async function submitClarification(ticketId: number) {
    const answer = (clarificationAnswers[ticketId] ?? "").trim();
    if (answer.length < 3) return;
    setClarifyingTicket(ticketId);
    setTicketError("");
    try {
      await apiRequest(`/tickets/${ticketId}/clarify`, { method: "POST", body: JSON.stringify({ answer }) }, session.access_token);
      setTicketMessage(`Clarification submitted for ticket #${ticketId}.`);
      setRefreshKey((key) => key + 1);
    } catch (reason) {
      setTicketError(reason instanceof Error ? reason.message : "Clarification could not be submitted.");
    } finally {
      setClarifyingTicket(null);
    }
  }

  async function sendFeedback(ticketId: number, action: "csat" | "reopen") {
    setFeedbackTicket(ticketId);
    setTicketError("");
    setTicketMessage("");
    try {
      if (action === "csat") {
        await apiRequest(`/tickets/${ticketId}/csat`, {
          method: "POST",
          body: JSON.stringify({ score: csatScores[ticketId] ?? 4 }),
        }, session.access_token);
        setTicketMessage(`Thanks for rating ticket #${ticketId}.`);
      } else {
        await apiRequest(`/tickets/${ticketId}/reopen`, { method: "POST" }, session.access_token);
        setTicketMessage(`Ticket #${ticketId} was reopened.`);
      }
      setRefreshKey((key) => key + 1);
    } catch (reason) {
      setTicketError(reason instanceof Error ? reason.message : "Feedback could not be saved.");
    } finally {
      setFeedbackTicket(null);
    }
  }

  return (
    <div>
      <div className="mb-6 flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-[#477b64]">Employee portal</p>
          <h2 className="mt-1 text-2xl font-semibold tracking-tight">Raise a request</h2>
          <p className="mt-1 text-sm text-[#69756c]">Signed in as {session.user.display_name}</p>
        </div>
        <button type="button" title="Sign out" aria-label="Sign out" onClick={onSignOut} className="grid size-9 shrink-0 place-items-center rounded-lg border border-[#d6ded7] text-[#526158] hover:bg-[#f3f5f2]"><LogOut size={17} /></button>
      </div>

      <div className="mb-5 flex items-center justify-between rounded-lg bg-[#edf3ee] px-3 py-2.5 text-sm">
        <span className="text-[#526158]">Pilot assignment</span>
        <span className="font-semibold capitalize text-[#245640]">{session.user.experiment_arm ?? "pending"}</span>
      </div>

      <form className="space-y-4" onSubmit={handleTicketSubmit}>
        <label className="block text-sm font-medium text-[#38443b]">Category
          <select name="category" value={category} onChange={(event) => setCategory(event.target.value)} className="mt-1.5 h-11 w-full rounded-lg border border-[#d6ded7] bg-white px-3">
            <option>Other / unclear</option><option>VPN access</option>
          </select>
        </label>
        <label className="block text-sm font-medium text-[#38443b]">Short title
          <input name="title" required minLength={3} maxLength={180} className="mt-1.5 h-11 w-full rounded-lg border border-[#d6ded7] bg-white px-3" placeholder="For example, VPN disconnects" />
        </label>
        <label className="flex items-center gap-2 text-sm font-medium text-[#38443b]">
          <input name="is_urgent" type="checkbox" className="size-4 accent-[#174c3d]" />
          Urgent / outage?
        </label>
        {session.user.experiment_arm === "treatment" && (
          <div className="space-y-4 border-l-2 border-[#80a58f] pl-3">
            <label className="block text-sm font-medium text-[#38443b]">What do you need help with?
              <input name="need_answer" required maxLength={1000} className="mt-1.5 h-10 w-full rounded-lg border border-[#d6ded7] bg-white px-3" />
            </label>
            <label className="block text-sm font-medium text-[#38443b]">What is affected?
              <input name="affected_answer" required maxLength={1000} className="mt-1.5 h-10 w-full rounded-lg border border-[#d6ded7] bg-white px-3" />
            </label>
            <label className="block text-sm font-medium text-[#38443b]">Are you blocked?
              <select name="blocked_answer" required className="mt-1.5 h-10 w-full rounded-lg border border-[#d6ded7] bg-white px-3">
                <option value="">Choose one</option><option value="yes">Yes</option><option value="partially">Partially</option><option value="no">No</option>
              </select>
            </label>
            <label className="block text-sm font-medium text-[#38443b]">Is this a request for access or a permission change?
              <select name="access_request_confirmed" required className="mt-1.5 h-10 w-full rounded-lg border border-[#d6ded7] bg-white px-3">
                <option value="">Choose one</option><option value="yes">Yes</option><option value="no">No</option><option value="not_sure">Not sure</option>
              </select>
            </label>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block text-sm font-medium text-[#38443b]">Device type (optional)
                <input name="device_type" maxLength={80} className="mt-1.5 h-10 w-full rounded-lg border border-[#d6ded7] bg-white px-3" />
              </label>
              <label className="block text-sm font-medium text-[#38443b]">Operating system (optional)
                <input name="os_name" maxLength={80} className="mt-1.5 h-10 w-full rounded-lg border border-[#d6ded7] bg-white px-3" />
              </label>
              <label className="block text-sm font-medium text-[#38443b]">VPN client version (optional)
                <input name="vpn_client_version" maxLength={80} className="mt-1.5 h-10 w-full rounded-lg border border-[#d6ded7] bg-white px-3" />
              </label>
              <label className="block text-sm font-medium text-[#38443b]">VPN error text (optional)
                <input name="vpn_error_text" maxLength={1000} className="mt-1.5 h-10 w-full rounded-lg border border-[#d6ded7] bg-white px-3" />
              </label>
            </div>
          </div>
        )}
        <label className="block text-sm font-medium text-[#38443b]">Follow-up to ticket # (optional)
          <input name="parent_ticket_id" type="number" min="1" className="mt-1.5 h-10 w-full rounded-lg border border-[#d6ded7] bg-white px-3" />
        </label>
        <label className="block text-sm font-medium text-[#38443b]">Description
          <textarea name="description" required minLength={5} maxLength={5000} rows={3} className="mt-1.5 w-full resize-y rounded-lg border border-[#d6ded7] bg-white px-3 py-2" placeholder="What happened, and when did it start?" />
        </label>
        <p className="text-xs leading-5 text-[#778078]">Do not include passwords or sensitive account details. This synthetic pilot does not notify a real support team or change access.</p>
        {(ticketError || intakeError) && <p role="alert" className="text-sm text-[#a33f35]">{ticketError || intakeError}</p>}
        {ticketMessage && <p role="status" className="text-sm font-medium text-[#34714f]">{ticketMessage}</p>}
        <button disabled={submitting || intakeEventId === null} className="flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-[#174c3d] px-4 font-medium text-white disabled:opacity-60">
          <Send size={16} />{submitting ? "Submitting..." : intakeEventId === null ? "Preparing intake..." : "Submit ticket"}
        </button>
      </form>

      <div className="mt-7 border-t border-[#edf0ec] pt-5">
        <div className="mb-3 flex items-center justify-between gap-2">
          <h3 className="text-base font-semibold">Your tickets</h3>
          <button type="button" title="Refresh ticket status" aria-label="Refresh ticket status" onClick={() => setRefreshKey((key) => key + 1)} className="grid size-8 place-items-center rounded-md text-[#526158] hover:bg-[#f3f5f2]"><RefreshCw size={16} /></button>
        </div>
        {ticketError && !tickets.length && <p role="alert" className="text-sm text-[#a33f35]">{ticketError}</p>}
        {!tickets.length && <p className="rounded-lg bg-[#f3f5f2] px-3 py-4 text-sm text-[#778078]">No tickets yet. Submitted tickets will appear here.</p>}
        <ul className="space-y-3">
          {tickets.map((ticket) => (
            <li key={ticket.id} className="rounded-lg border border-[#dce3dc] p-3">
              <div className="flex items-start justify-between gap-3">
                <div><p className="text-xs text-[#778078]">Ticket #{ticket.id} · {ticket.category}</p><p className="mt-1 font-medium">{ticket.title}</p></div>
                <span className="rounded-full bg-[#edf3ee] px-2 py-1 text-xs font-medium capitalize text-[#245640]">{ticket.status}</span>
              </div>
              <p className="mt-2 text-sm text-[#647168]">{ticket.status_message}</p>
              {ticket.is_urgent && <p className="mt-1 text-xs font-semibold text-[#a33f35]">Urgent / outage flagged</p>}
              {ticket.status === "clarifying" && ticket.clarification_question && <div className="mt-3 rounded-md border border-[#d6ded7] bg-[#f7faf7] p-3">
                <p className="text-sm font-medium text-[#38443b]">{ticket.clarification_question}</p>
                <label className="mt-2 block text-xs text-[#647168]">Your answer
                  <input aria-label={`Clarification answer for ticket ${ticket.id}`} value={clarificationAnswers[ticket.id] ?? ""} onChange={(event) => setClarificationAnswers({ ...clarificationAnswers, [ticket.id]: event.target.value })} className="mt-1 h-9 w-full rounded-md border border-[#d6ded7] bg-white px-2 text-sm" />
                </label>
                <button type="button" disabled={clarifyingTicket === ticket.id || (clarificationAnswers[ticket.id] ?? "").trim().length < 3} onClick={() => void submitClarification(ticket.id)} className="mt-2 h-9 rounded-md bg-[#174c3d] px-3 text-xs font-medium text-white disabled:opacity-50">{clarifyingTicket === ticket.id ? "Sending..." : "Send clarification"}</button>
              </div>}
              {ticket.approval_status === "pending" && <p className="mt-1 text-xs font-medium text-[#8a5b1d]">A human approver must decide this request. No access is granted automatically.</p>}
              {ticket.approval_status === "approved" && <p className="mt-1 text-xs text-[#526158]">Human approval recorded. Any required provisioning remains a separate support action.</p>}
              {ticket.approval_status === "rejected" && <p className="mt-1 text-xs text-[#a33f35]">The human approver rejected this request.</p>}
              {ticket.assigned_team && <p className="mt-1 text-xs text-[#778078]">Routed to {ticket.assigned_team}{ticket.confidence_band === "rule" ? " · rule-based route" : ticket.confidence !== null ? ` · synthetic model confidence ${(ticket.confidence * 100).toFixed(0)}%` : ""}</p>}
              {ticket.parent_ticket_id && <p className="mt-1 text-xs text-[#778078]">Follow-up to ticket #{ticket.parent_ticket_id}</p>}
              {ticket.status === "closed" && (
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  {ticket.csat_score === null ? <>
                    <label className="text-xs text-[#647168]">Rate resolution
                      <select aria-label={`CSAT for ticket ${ticket.id}`} value={csatScores[ticket.id] ?? 4} onChange={(event) => setCsatScores({ ...csatScores, [ticket.id]: Number(event.target.value) })} className="ml-2 h-8 rounded border border-[#d6ded7] bg-white px-2">
                        {[1, 2, 3, 4, 5].map((score) => <option key={score} value={score}>{score}</option>)}
                      </select>
                    </label>
                    <button type="button" disabled={feedbackTicket === ticket.id} onClick={() => void sendFeedback(ticket.id, "csat")} className="h-8 rounded-md border border-[#d6ded7] px-2 text-xs font-medium">Submit CSAT</button>
                  </> : <p className="text-xs text-[#526158]">Your rating: {ticket.csat_score}/5</p>}
                  <button type="button" disabled={feedbackTicket === ticket.id} onClick={() => void sendFeedback(ticket.id, "reopen")} className="h-8 rounded-md border border-[#d6ded7] px-2 text-xs font-medium">Reopen ticket</button>
                </div>
              )}
            </li>
          ))}
        </ul>
        <p className="mt-3 text-xs leading-5 text-[#818a83]">Status refreshes automatically every 15 seconds. Any model confidence shown is a shadow-mode estimate on synthetic data, not measured accuracy.</p>
      </div>
    </div>
  );
}
