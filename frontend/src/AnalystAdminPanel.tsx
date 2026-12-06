import { CircleAlert } from "lucide-react";
import { lazy, Suspense } from "react";

const TimeBucketChart = lazy(() => import("./TimeBucketChart"));

export type ArmMetrics = {
  tickets: number;
  mean_resolution_hours: number | null;
  median_resolution_hours: number | null;
  p90_resolution_hours: number | null;
  misroute_rate: number | null;
  auto_routed_share: number;
  override_rate: number;
  p75_resolution_hours: number | null;
  ttfca_mean_hours: number | null;
  ttfca_median_hours: number | null;
  first_assignment_wait_mean_hours: number | null;
  wrong_queue_time_mean_hours: number | null;
  approval_wait_mean_hours: number | null;
  idle_time_mean_hours: number | null;
  active_work_mean_hours: number | null;
  triage_queue_size: number;
  triage_queue_age_minutes: number;
  csat_mean: number | null;
  csat_response_rate: number;
  reopen_rate: number;
  repeat_contact_rate: number;
  intake_mean_minutes: number | null;
  intake_abandonment_rate: number;
};

export type Summary = {
  label: string;
  total_tickets: number;
  open_triage: number;
  triage_age_minutes: number;
  stuck_flagged: number;
  stuck_escalated: number;
  by_arm: Record<string, ArmMetrics>;
};

export type Thresholds = { high_threshold: number; medium_threshold: number; shadow_mode: boolean; p_h?: number; t_hours?: number; d_hours?: number; break_even?: number; gate_passed?: boolean | null; override_reason?: string };
export type StuckThresholds = {
  p75_hours: number;
  p90_hours: number;
  p75_override_hours: number | null;
  p90_override_hours: number | null;
};
export type AuditEvent = { id: number; actor_username: string | null; event_type: string; entity_type: string; entity_id: string; created_at: string };
export type ShadowBand = { share: number; holdout_precision: number | null; minimum_precision: number | null; passes: boolean | null };
export type ShadowReport = { label: string; holdout_size: number; overall_accuracy: number; bands: Record<string, ShadowBand> };
export type Decision = {
  verdict: "SCALE" | "ITERATE" | "STOP";
  rules: Record<string, boolean>;
  failed_rules: string[];
  resolution_mean_difference_ci: { estimate: number | null; lower: number | null; upper: number | null };
  reopen_difference_ci: { estimate: number | null; lower: number | null; upper: number | null };
};
export type ApprovalAudit = { id: number; ticket_id: number; employee_name: string; ticket_title: string; action_type: string; status: string; decision_note: string | null; context_summary?: string | null; authority?: string | null };
export type ApprovalSettings = { approval_at_creation_enabled: boolean; measured_wait_hours: number | null; approval_swap_threshold_hours?: number };
export type RoutingWorkflowSettings = { clarification_timeout_minutes: number; triage_weekly_capacity_minutes: number };
export type Week6Gate = { passed: boolean; coverage: number; precision: number | null; evaluated_tickets: number; high_band_tickets: number; minimum_coverage: number; minimum_precision: number };

function formatRate(rate: number | null) {
  return rate === null ? "No closed tickets" : `${(rate * 100).toFixed(1)}%`;
}

export default function AnalystAdminPanel({
  role,
  summary,
  shadowReport,
  thresholds,
  auditEvents,
  busy,
  onThresholdChange,
  onSaveThresholds,
  stuckThresholds,
  onStuckThresholdChange,
  onSaveStuckThresholds,
  decision,
  approvalAudit = [],
  onAuditResult = () => undefined,
  approvalSettings = null,
  onApprovalSettingsChange = () => undefined,
  onSaveApprovalSettings = () => undefined,
  workflowSettings = null,
  onWorkflowSettingsChange = () => undefined,
  onSaveWorkflowSettings = () => undefined,
  week6Gate = null,
  scenario = "baseline",
  onScenarioChange = () => undefined,
}: {
  role: "analyst" | "admin";
  summary: Summary | null;
  shadowReport: ShadowReport | null;
  thresholds: Thresholds | null;
  auditEvents: AuditEvent[];
  busy: boolean;
  onThresholdChange: (value: Thresholds) => void;
  onSaveThresholds: () => void;
  stuckThresholds: StuckThresholds | null;
  onStuckThresholdChange: (value: StuckThresholds) => void;
  onSaveStuckThresholds: () => void;
  decision: Decision | null;
  approvalAudit?: ApprovalAudit[];
  onAuditResult?: (id: number, ok: boolean) => void;
  approvalSettings?: ApprovalSettings | null;
  onApprovalSettingsChange?: (value: ApprovalSettings) => void;
  onSaveApprovalSettings?: () => void;
  workflowSettings?: RoutingWorkflowSettings | null;
  onWorkflowSettingsChange?: (value: RoutingWorkflowSettings) => void;
  onSaveWorkflowSettings?: () => void;
  week6Gate?: Week6Gate | null;
  scenario?: "baseline" | "pilot" | "pilot_illustrative" | "all";
  onScenarioChange?: (scenario: "baseline" | "pilot" | "pilot_illustrative" | "all") => void;
}) {
  return (
    <div>
      <p className="mb-4 rounded-lg border border-[#d6ded7] bg-[#f3f5f2] px-3 py-2 text-sm font-medium text-[#38443b]">Synthetic data - no real accuracy or effect is claimed</p>
      <label className="mb-4 flex items-center gap-3 text-sm font-medium">Analytics scenario
        <select aria-label="Analytics scenario" value={scenario} onChange={(event) => onScenarioChange(event.target.value as "baseline" | "pilot" | "pilot_illustrative" | "all")} className="h-9 rounded-md border border-[#d6ded7] bg-white px-2">
          <option value="baseline">Baseline seeded history</option>
          <option value="pilot">Live pilot tickets</option>
          <option value="pilot_illustrative">Illustrative pilot simulation</option>
          <option value="all">All scenarios</option>
        </select>
      </label>
      {scenario === "pilot_illustrative" && <p role="alert" className="mb-4 rounded-lg bg-[#fff7e9] px-3 py-2 text-sm font-medium text-[#745321]">ILLUSTRATIVE - NOT EVIDENCE</p>}
      {summary && <>
        <p className="mb-4 rounded-lg bg-[#edf3ee] px-3 py-2 text-xs font-medium text-[#245640]">{summary.label} · {summary.total_tickets.toLocaleString()} synthetic tickets</p>
        <div className="mb-5 grid grid-cols-2 gap-3">
          <div className="rounded-lg border border-[#dce3dc] p-3"><p className="text-xs text-[#778078]">Open triage</p><p className="mt-1 text-2xl font-semibold">{summary.open_triage}</p></div>
          <div className="rounded-lg border border-[#dce3dc] p-3"><p className="text-xs text-[#778078]">Oldest triage age</p><p className="mt-1 text-2xl font-semibold">{summary.triage_age_minutes}m</p></div>
          <div className="rounded-lg border border-[#dce3dc] p-3"><p className="text-xs text-[#778078]">Stuck flags · above P75</p><p className="mt-1 text-2xl font-semibold">{summary.stuck_flagged}</p></div>
          <div className="rounded-lg border border-[#dce3dc] p-3"><p className="text-xs text-[#778078]">Escalations · above P90</p><p className="mt-1 text-2xl font-semibold">{summary.stuck_escalated}</p></div>
        </div>
        <div className="overflow-x-auto rounded-lg border border-[#dce3dc]">
          <table className="w-full min-w-[620px] text-left text-sm">
            <thead className="bg-[#f3f5f2] text-xs text-[#647168]"><tr><th className="px-3 py-2">Arm / tickets</th><th className="px-3 py-2">Median / mean</th><th className="px-3 py-2">P75 / P90</th><th className="px-3 py-2">Misroute</th><th className="px-3 py-2">TTFCA mean / median</th><th className="px-3 py-2">CSAT / response</th><th className="px-3 py-2">Reopen / repeat</th><th className="px-3 py-2">Intake / abandonment</th><th className="px-3 py-2">Auto / override</th></tr></thead>
            <tbody>{Object.entries(summary.by_arm).map(([arm, metrics]) => <tr key={arm} className="border-t border-[#edf0ec]"><th className="px-3 py-3 capitalize">{arm} · {metrics.tickets}</th><td className="px-3 py-3">{metrics.median_resolution_hours ?? "-"}h / {metrics.mean_resolution_hours ?? "-"}h</td><td className="px-3 py-3">{metrics.p75_resolution_hours ?? "-"}h / {metrics.p90_resolution_hours ?? "-"}h</td><td className="px-3 py-3">{formatRate(metrics.misroute_rate)}</td><td className="px-3 py-3">{metrics.ttfca_mean_hours ?? "-"}h / {metrics.ttfca_median_hours ?? "-"}h</td><td className="px-3 py-3">{metrics.csat_mean ?? "-"} / {formatRate(metrics.csat_response_rate)}</td><td className="px-3 py-3">{formatRate(metrics.reopen_rate)} / {formatRate(metrics.repeat_contact_rate)}</td><td className="px-3 py-3">{metrics.intake_mean_minutes ?? "-"}m / {formatRate(metrics.intake_abandonment_rate)}</td><td className="px-3 py-3">{formatRate(metrics.auto_routed_share)} / {formatRate(metrics.override_rate)}</td></tr>)}</tbody>
          </table>
        </div>
        <h3 className="mt-6 font-semibold">Mean time by bucket</h3>
        <Suspense fallback={<p className="mt-2 text-sm text-[#778078]">Loading time buckets...</p>}>
          <TimeBucketChart data={Object.entries(summary.by_arm).map(([arm, metrics]) => ({
              arm,
              firstAssignment: metrics.first_assignment_wait_mean_hours ?? 0,
              wrongQueue: metrics.wrong_queue_time_mean_hours ?? 0,
              approval: metrics.approval_wait_mean_hours ?? 0,
              idle: metrics.idle_time_mean_hours ?? 0,
              active: metrics.active_work_mean_hours ?? 0,
            }))} />
        </Suspense>
      </>}
      {decision && <section className="mt-6 rounded-lg border border-[#dce3dc] p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div><p className="text-xs font-semibold uppercase tracking-wide text-[#778078]">Pilot decision · synthetic rules</p><h3 className="mt-1 text-xl font-semibold">{decision.verdict}</h3></div>
          <p className="text-sm text-[#647168]">Mean difference 95% cluster CI: {decision.resolution_mean_difference_ci.lower?.toFixed(2) ?? "-"}h to {decision.resolution_mean_difference_ci.upper?.toFixed(2) ?? "-"}h</p>
        </div>
        <ul className="mt-3 grid gap-2 text-sm sm:grid-cols-2">
          {Object.entries(decision.rules).map(([rule, passed]) => <li key={rule} className={`rounded-md px-3 py-2 ${passed ? "bg-[#edf3ee] text-[#245640]" : "bg-[#f3f5f2] text-[#647168]"}`}>{passed ? "Pass" : "Not met"} · {rule.replaceAll("_", " ")}</li>)}
        </ul>
      </section>}
      {week6Gate && <section aria-label="Week-6 routing gate" className="mt-6 rounded-lg border border-[#dce3dc] p-4">
        <p className="text-xs font-semibold uppercase tracking-wide text-[#778078]">Week-6 go-live gate · synthetic closed-ticket shadow predictions</p>
        <h3 className="mt-1 text-lg font-semibold">{week6Gate.passed ? "PASS" : "NOT PASSED"}</h3>
        <p className="mt-1 text-sm text-[#647168]">High-band share {(week6Gate.coverage * 100).toFixed(1)}% (minimum {(week6Gate.minimum_coverage * 100).toFixed(0)}%) · precision {week6Gate.precision === null ? "not measurable" : `${(week6Gate.precision * 100).toFixed(1)}%`} (minimum {(week6Gate.minimum_precision * 100).toFixed(0)}%)</p>
        <p className="mt-1 text-xs text-[#778078]">{week6Gate.high_band_tickets} of {week6Gate.evaluated_tickets} closed tickets met the HIGH threshold.</p>
      </section>}
      {shadowReport && <div className="mt-6 border-t border-[#edf0ec] pt-5">
        <h3 className="font-semibold">Classifier shadow report</h3>
        <p className="mt-1 text-xs text-[#778078]">{shadowReport.label} · hold-out n={shadowReport.holdout_size} · accuracy {(shadowReport.overall_accuracy * 100).toFixed(1)}%</p>
        <div className="mt-3 grid gap-2 sm:grid-cols-3">
          {Object.entries(shadowReport.bands).map(([band, result]) => <div key={band} className="rounded-lg border border-[#dce3dc] p-3">
            <p className="text-sm font-semibold capitalize">{band}</p>
            <p className="mt-1 text-xs text-[#647168]">Share {(result.share * 100).toFixed(1)}% · precision {result.holdout_precision === null ? "not measurable" : `${(result.holdout_precision * 100).toFixed(1)}%`}</p>
            {result.minimum_precision !== null && <p className={`mt-2 text-xs font-medium ${result.passes ? "text-[#34714f]" : "text-[#a33f35]"}`}>{result.passes ? "Pass" : "Fail"} · target {(result.minimum_precision * 100).toFixed(0)}%</p>}
          </div>)}
        </div>
      </div>}
      {role === "admin" && thresholds && <div className="mt-7 border-t border-[#edf0ec] pt-5">
        <h3 className="font-semibold">Routing confidence gates</h3>
        <p className="mt-1 text-xs text-[#778078]">Applies to new treatment tickets. Existing tickets are unchanged. Break-even: {thresholds.break_even?.toFixed(2) ?? "0.70"} (p_h − t / d).</p>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <label className="text-sm font-medium">High confidence
            <input aria-label="High confidence threshold" type="number" min="0.75" max="1" step="0.01" value={thresholds.high_threshold} onChange={(event) => onThresholdChange({ ...thresholds, high_threshold: Number(event.target.value) })} className="mt-1.5 h-10 w-full rounded-md border border-[#d6ded7] px-3" />
          </label>
          <label className="text-sm font-medium">Human triage accuracy (p_h)
            <input aria-label="Human triage accuracy" type="number" min="0.5" max="1" step="0.01" value={thresholds.p_h ?? 0.8} onChange={(event) => onThresholdChange({ ...thresholds, p_h: Number(event.target.value) })} className="mt-1.5 h-10 w-full rounded-md border border-[#d6ded7] px-3" />
          </label>
          <label className="text-sm font-medium">Triage delay (hours)
            <input aria-label="Triage delay hours" type="number" min="0.01" max="24" step="0.1" value={thresholds.t_hours ?? 1} onChange={(event) => onThresholdChange({ ...thresholds, t_hours: Number(event.target.value) })} className="mt-1.5 h-10 w-full rounded-md border border-[#d6ded7] px-3" />
          </label>
          <label className="text-sm font-medium">Misroute cost (hours)
            <input aria-label="Misroute cost hours" type="number" min="0.01" max="100" step="0.1" value={thresholds.d_hours ?? 10} onChange={(event) => onThresholdChange({ ...thresholds, d_hours: Number(event.target.value) })} className="mt-1.5 h-10 w-full rounded-md border border-[#d6ded7] px-3" />
          </label>
          <label className="text-sm font-medium">Medium confidence
            <input aria-label="Medium confidence threshold" type="number" min="0.5" max="0.9" step="0.01" value={thresholds.medium_threshold} onChange={(event) => onThresholdChange({ ...thresholds, medium_threshold: Number(event.target.value) })} className="mt-1.5 h-10 w-full rounded-md border border-[#d6ded7] px-3" />
          </label>
        </div>
        <label className="mt-4 flex items-center gap-3 text-sm font-medium">
          <input type="checkbox" checked={thresholds.shadow_mode} onChange={(event) => onThresholdChange({ ...thresholds, shadow_mode: event.target.checked })} className="size-4 accent-[#174c3d]" />
          Shadow mode (model suggestions go to human triage)
        </label>
        {!thresholds.shadow_mode && thresholds.gate_passed === false && <label className="mt-3 block text-sm font-medium">Written go-live override reason
          <textarea aria-label="Go-live override reason" minLength={10} value={thresholds.override_reason ?? ""} onChange={(event) => onThresholdChange({ ...thresholds, override_reason: event.target.value })} className="mt-1.5 w-full rounded-md border border-[#d6ded7] px-3 py-2" />
        </label>}
        {thresholds.medium_threshold >= thresholds.high_threshold && <p className="mt-2 flex items-center gap-2 text-sm text-[#a33f35]"><CircleAlert size={16} />High must be greater than medium.</p>}
        <button disabled={busy || thresholds.medium_threshold >= thresholds.high_threshold} onClick={onSaveThresholds} className="mt-4 h-10 rounded-md bg-[#174c3d] px-4 text-sm font-medium text-white disabled:opacity-50">Save thresholds</button>
      </div>}
      {role === "admin" && stuckThresholds && <div className="mt-7 border-t border-[#edf0ec] pt-5">
        <h3 className="font-semibold">Stuck-ticket thresholds</h3>
        <p className="mt-1 text-xs text-[#778078]">Historical defaults: P75 {stuckThresholds.p75_hours.toFixed(1)}h / P90 {stuckThresholds.p90_hours.toFixed(1)}h. Leave an override blank to use history.</p>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <label className="text-sm font-medium">P75 override (hours)
            <input aria-label="P75 stuck threshold override" type="number" min="0.01" max="720" step="0.1" value={stuckThresholds.p75_override_hours ?? ""} onChange={(event) => onStuckThresholdChange({ ...stuckThresholds, p75_override_hours: event.target.value === "" ? null : Number(event.target.value) })} className="mt-1.5 h-10 w-full rounded-md border border-[#d6ded7] px-3" />
          </label>
          <label className="text-sm font-medium">P90 override (hours)
            <input aria-label="P90 stuck threshold override" type="number" min="0.01" max="720" step="0.1" value={stuckThresholds.p90_override_hours ?? ""} onChange={(event) => onStuckThresholdChange({ ...stuckThresholds, p90_override_hours: event.target.value === "" ? null : Number(event.target.value) })} className="mt-1.5 h-10 w-full rounded-md border border-[#d6ded7] px-3" />
          </label>
        </div>
        <button disabled={busy} onClick={onSaveStuckThresholds} className="mt-4 h-10 rounded-md bg-[#174c3d] px-4 text-sm font-medium text-white disabled:opacity-50">Save stuck thresholds</button>
      </div>}
      {role === "admin" && <div className="mt-7 border-t border-[#edf0ec] pt-5">
        <h3 className="font-semibold">Recent audit events</h3>
        {!auditEvents.length && <p className="mt-2 text-sm text-[#778078]">No recorded events yet.</p>}
        <ul className="mt-3 divide-y divide-[#edf0ec]">
          {auditEvents.slice(0, 12).map((event) => <li key={event.id} className="flex flex-wrap justify-between gap-2 py-2 text-xs">
            <span className="font-medium text-[#38443b]">{event.event_type.replaceAll("_", " ")} · {event.entity_type} #{event.entity_id}</span>
            <span className="text-[#778078]">{event.actor_username ?? "system"} · {new Date(event.created_at).toLocaleString()}</span>
          </li>)}
        </ul>
      </div>}
      {(role === "admin" || role === "analyst") && <div className="mt-7 border-t border-[#edf0ec] pt-5">
        <h3 className="font-semibold">Weekly privileged audit sample</h3>
        <p className="mt-1 text-xs text-[#778078]">Reproducible sample of decided approvals from the last seven days.</p>
        {!approvalAudit.length && <p className="mt-2 text-sm text-[#778078]">No decided approvals in the sample window.</p>}
        <ul className="mt-3 space-y-2">{approvalAudit.map((item) => <li key={item.id} className="rounded-md border border-[#dce3dc] p-3 text-xs"><p className="font-medium">Approval #{item.id} · {item.action_type.replaceAll("_", " ")} · {item.authority ?? "no authority"}</p><p className="mt-1 text-[#647168]">{item.context_summary ?? "No context"}</p><div className="mt-2 flex gap-2"><button type="button" disabled={busy} onClick={() => onAuditResult(item.id, true)} className="rounded border border-[#d6ded7] px-2 py-1">Audit OK</button><button type="button" disabled={busy} onClick={() => onAuditResult(item.id, false)} className="rounded border border-[#d6ded7] px-2 py-1 text-[#a33f35]">Mark error</button></div></li>)}</ul>
      </div>}
      {role === "admin" && approvalSettings && <div className="mt-7 border-t border-[#edf0ec] pt-5">
        <h3 className="font-semibold">Approval timing policy</h3>
        <p className="mt-1 text-xs text-[#778078]">Measured approval wait: {approvalSettings.measured_wait_hours === null ? "no decided approvals" : `${approvalSettings.measured_wait_hours.toFixed(2)}h`} · deck rule: use only if the week-2 wait is about 2h or more.</p>
        <label className="mt-3 flex items-center gap-3 text-sm font-medium"><input type="checkbox" checked={approvalSettings.approval_at_creation_enabled} onChange={(event) => onApprovalSettingsChange({ ...approvalSettings, approval_at_creation_enabled: event.target.checked })} className="size-4 accent-[#174c3d]" />Create treatment approvals at intake</label>
        <label className="mt-3 block text-sm font-medium">Approval swap threshold (hours)
          <input aria-label="Approval swap threshold hours" type="number" min="0" max="100" step="0.1" value={approvalSettings.approval_swap_threshold_hours ?? 3.5} onChange={(event) => onApprovalSettingsChange({ ...approvalSettings, approval_swap_threshold_hours: Number(event.target.value) })} className="mt-1 h-10 w-full rounded-md border border-[#d6ded7] px-3" />
        </label>
        <button type="button" disabled={busy} onClick={onSaveApprovalSettings} className="mt-3 h-9 rounded-md bg-[#174c3d] px-3 text-sm font-medium text-white">Save approval policy</button>
      </div>}
      {role === "admin" && workflowSettings && <div className="mt-7 border-t border-[#edf0ec] pt-5">
        <h3 className="font-semibold">Routing workflow capacity</h3>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <label className="text-sm font-medium">Clarification timeout (minutes)
            <input aria-label="Clarification timeout minutes" type="number" min="1" max="1440" value={workflowSettings.clarification_timeout_minutes} onChange={(event) => onWorkflowSettingsChange({ ...workflowSettings, clarification_timeout_minutes: Number(event.target.value) })} className="mt-1 h-10 w-full rounded-md border border-[#d6ded7] px-3" />
          </label>
          <label className="text-sm font-medium">Weekly triage capacity (minutes)
            <input aria-label="Weekly triage capacity minutes" type="number" min="2" max="100000" value={workflowSettings.triage_weekly_capacity_minutes} onChange={(event) => onWorkflowSettingsChange({ ...workflowSettings, triage_weekly_capacity_minutes: Number(event.target.value) })} className="mt-1 h-10 w-full rounded-md border border-[#d6ded7] px-3" />
          </label>
        </div>
        <button type="button" disabled={busy} onClick={onSaveWorkflowSettings} className="mt-3 h-9 rounded-md bg-[#174c3d] px-3 text-sm font-medium text-white">Save workflow settings</button>
      </div>}
      <p className="mt-4 text-xs leading-5 text-[#818a83]">{shadowReport?.label ?? "Shadow-mode estimate on synthetic data"}; seeded data is not evidence of a treatment effect.</p>
    </div>
  );
}