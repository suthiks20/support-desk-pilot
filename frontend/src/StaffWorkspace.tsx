import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { apiRequest } from "./api";
import AnalystAdminPanel, {
  type AuditEvent,
  type ApprovalAudit,
  type ApprovalSettings,
  type RoutingWorkflowSettings,
  type Week6Gate,
  type Decision,
  type ShadowReport,
  type StuckThresholds,
  type Summary,
  type Thresholds,
} from "./AnalystAdminPanel";
import StaffQueues, { type Approval, type StaffTicket } from "./StaffQueues";
import type { Session } from "./types";

type QueueRole = "triage_agent" | "resolver" | "approver";
type Props = { session: Session; onSignOut: () => void };

export default function StaffWorkspace({ session, onSignOut }: Props) {
  const role = session.user.role;
  const queueRole: QueueRole | null = role === "triage_agent" || role === "resolver" || role === "approver" ? role : null;
  const [tickets, setTickets] = useState<StaffTicket[]>([]);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [decision, setDecision] = useState<Decision | null>(null);
  const [shadowReport, setShadowReport] = useState<ShadowReport | null>(null);
  const [thresholds, setThresholds] = useState<Thresholds | null>(null);
  const [stuckThresholds, setStuckThresholds] = useState<StuckThresholds | null>(null);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);
  const [approvalAudit, setApprovalAudit] = useState<ApprovalAudit[]>([]);
  const [approvalSettings, setApprovalSettings] = useState<ApprovalSettings | null>(null);
  const [workflowSettings, setWorkflowSettings] = useState<RoutingWorkflowSettings | null>(null);
  const [week6Gate, setWeek6Gate] = useState<Week6Gate | null>(null);
  const [scenario, setScenario] = useState<"baseline" | "pilot" | "pilot_illustrative" | "all">("baseline");
  const [capacity, setCapacity] = useState<{ used_minutes: number; capacity_minutes: number; overflow_count: number } | null>(null);

  useEffect(() => {
    let active = true;
    async function loadWorkspace() {
      setError("");
      try {
        if (role === "triage_agent") {
          const [data, budget] = await Promise.all([
            apiRequest<StaffTicket[]>("/staff/triage/queue", {}, session.access_token),
            apiRequest<{ used_minutes: number; capacity_minutes: number; overflow_count: number }>("/staff/triage/capacity", {}, session.access_token),
          ]);
          if (active) { setTickets(data); setCapacity(budget); }
        } else if (role === "resolver") {
          const data = await apiRequest<StaffTicket[]>("/staff/resolver/queue", {}, session.access_token);
          if (active) setTickets(data);
        } else if (role === "approver") {
          const data = await apiRequest<Approval[]>("/approvals", {}, session.access_token);
          if (active) setApprovals(data);
        } else if (role === "analyst") {
          const [data, report, pilotDecision, sample, gate] = await Promise.all([
            apiRequest<Summary>(`/analytics/summary?scenario=${scenario}`, {}, session.access_token),
            apiRequest<ShadowReport>("/analytics/shadow-report", {}, session.access_token),
            apiRequest<Decision>(`/analytics/decision?scenario=${scenario}`, {}, session.access_token),
            apiRequest<ApprovalAudit[]>("/approvals/audit-sample", {}, session.access_token),
            apiRequest<Week6Gate>("/analytics/week6-gate", {}, session.access_token),
          ]);
          if (active) {
            setSummary(data);
            setShadowReport(report);
            setDecision(pilotDecision);
            setApprovalAudit(sample);
            setWeek6Gate(gate);
          }
        } else if (role === "admin") {
          const [metrics, settings, stuckSettings, events, report, pilotDecision, sample, approvalPolicy, workflowPolicy, gate] = await Promise.all([
            apiRequest<Summary>(`/analytics/summary?scenario=${scenario}`, {}, session.access_token),
            apiRequest<Thresholds>("/admin/thresholds", {}, session.access_token),
            apiRequest<StuckThresholds>("/admin/stuck-thresholds", {}, session.access_token),
            apiRequest<AuditEvent[]>("/admin/audit", {}, session.access_token),
            apiRequest<ShadowReport>("/analytics/shadow-report", {}, session.access_token),
            apiRequest<Decision>(`/analytics/decision?scenario=${scenario}`, {}, session.access_token),
            apiRequest<ApprovalAudit[]>("/approvals/audit-sample", {}, session.access_token),
            apiRequest<ApprovalSettings>("/admin/approval-settings", {}, session.access_token),
            apiRequest<RoutingWorkflowSettings>("/admin/routing-workflow-settings", {}, session.access_token),
            apiRequest<Week6Gate>("/analytics/week6-gate", {}, session.access_token),
          ]);
          if (active) {
            setSummary(metrics);
            setThresholds(settings);
            setStuckThresholds(stuckSettings);
            setAuditEvents(events);
            setShadowReport(report);
            setDecision(pilotDecision);
            setApprovalAudit(sample);
            setApprovalSettings(approvalPolicy);
            setWorkflowSettings(workflowPolicy);
            setWeek6Gate(gate);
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
  }, [role, session, reload, scenario]);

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

  function decideApproval(approvalId: number, decision: "approve" | "reject") {
    const note = decision === "approve" ? "Approved by human approver." : "Rejected by human approver.";
    void perform(
      () => apiRequest(`/approvals/${approvalId}/decision`, {
        method: "POST",
        body: JSON.stringify({ decision, note }),
      }, session.access_token),
      `Approval ${decision === "approve" ? "recorded" : "rejected"}. No access was provisioned by this application.`,
    );
  }

  async function saveThresholds() {
    if (!thresholds) return;
    await perform(
      async () => {
        const saved = await apiRequest<Thresholds>("/admin/thresholds", {
          method: "PUT",
          body: JSON.stringify(thresholds),
        }, session.access_token);
        setThresholds(saved);
      },
      "Routing thresholds saved and recorded in the audit log.",
    );
  }

  async function saveStuckThresholds() {
    if (!stuckThresholds) return;
    await perform(
      async () => {
        const saved = await apiRequest<StuckThresholds>("/admin/stuck-thresholds", {
          method: "PUT",
          body: JSON.stringify({
            p75_override_hours: stuckThresholds.p75_override_hours,
            p90_override_hours: stuckThresholds.p90_override_hours,
          }),
        }, session.access_token);
        setStuckThresholds(saved);
      },
      "Stuck-ticket thresholds saved and recorded in the audit log.",
    );
  }

  async function saveApprovalSettings() {
    if (!approvalSettings) return;
    await perform(
      async () => {
        const saved = await apiRequest<ApprovalSettings>("/admin/approval-settings", { method: "PUT", body: JSON.stringify(approvalSettings) }, session.access_token);
        setApprovalSettings(saved);
      },
      "Approval policy saved and audited.",
    );
  }

  function recordAuditResult(id: number, ok: boolean) {
    void perform(
      () => apiRequest(`/approvals/audit-sample/${id}/result`, { method: "POST", body: JSON.stringify({ ok, note: ok ? "Weekly sample check passed." : "Weekly sample found a privileged action error." }) }, session.access_token),
      ok ? "Audit result recorded." : "Privileged error recorded; pilot decision will STOP.",
    );
  }

  async function saveWorkflowSettings() {
    if (!workflowSettings) return;
    await perform(
      async () => {
        const saved = await apiRequest<RoutingWorkflowSettings>("/admin/routing-workflow-settings", { method: "PUT", body: JSON.stringify(workflowSettings) }, session.access_token);
        setWorkflowSettings(saved);
      },
      "Clarification timeout and triage capacity saved and audited.",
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

      {queueRole && <StaffQueues
        role={queueRole}
        session={session}
        tickets={tickets}
        approvals={approvals}
        busy={busy}
        error={error}
        onAction={(action, success) => void perform(action, success)}
        onApprovalDecision={decideApproval}
        capacity={capacity}
      />}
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
          approvalAudit={approvalAudit}
          onAuditResult={recordAuditResult}
          approvalSettings={approvalSettings}
          onApprovalSettingsChange={setApprovalSettings}
          onSaveApprovalSettings={() => void saveApprovalSettings()}
          workflowSettings={workflowSettings}
          onWorkflowSettingsChange={setWorkflowSettings}
          onSaveWorkflowSettings={() => void saveWorkflowSettings()}
          week6Gate={week6Gate}
          scenario={scenario}
          onScenarioChange={setScenario}
        />
      )}
    </section>
  );
}
