import { CircleAlert } from "lucide-react";

export type ArmMetrics = {
  tickets: number;
  mean_resolution_hours: number | null;
  median_resolution_hours: number | null;
  p90_resolution_hours: number | null;
  misroute_rate: number | null;
  auto_routed_share: number;
  override_rate: number;
};

export type Summary = {
  label: string;
  total_tickets: number;
  open_triage: number;
  triage_age_minutes: number;
  by_arm: Record<string, ArmMetrics>;
};

export type Thresholds = { high_threshold: number; medium_threshold: number; shadow_mode: boolean };
export type AuditEvent = { id: number; actor_username: string | null; event_type: string; entity_type: string; entity_id: string; created_at: string };
export type ShadowBand = { share: number; holdout_precision: number | null; minimum_precision: number | null; passes: boolean | null };
export type ShadowReport = { label: string; holdout_size: number; overall_accuracy: number; bands: Record<string, ShadowBand> };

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
}: {
  role: "analyst" | "admin";
  summary: Summary | null;
  shadowReport: ShadowReport | null;
  thresholds: Thresholds | null;
  auditEvents: AuditEvent[];
  busy: boolean;
  onThresholdChange: (value: Thresholds) => void;
  onSaveThresholds: () => void;
}) {
  return (
    <div>
      <p className="mb-4 rounded-lg border border-[#d6ded7] bg-[#f3f5f2] px-3 py-2 text-sm font-medium text-[#38443b]">Synthetic data - no real accuracy or effect is claimed</p>
      {summary && <>
        <p className="mb-4 rounded-lg bg-[#edf3ee] px-3 py-2 text-xs font-medium text-[#245640]">{summary.label} · {summary.total_tickets.toLocaleString()} synthetic tickets</p>
        <div className="mb-5 grid grid-cols-2 gap-3">
          <div className="rounded-lg border border-[#dce3dc] p-3"><p className="text-xs text-[#778078]">Open triage</p><p className="mt-1 text-2xl font-semibold">{summary.open_triage}</p></div>
          <div className="rounded-lg border border-[#dce3dc] p-3"><p className="text-xs text-[#778078]">Oldest triage age</p><p className="mt-1 text-2xl font-semibold">{summary.triage_age_minutes}m</p></div>
        </div>
        <div className="overflow-x-auto rounded-lg border border-[#dce3dc]">
          <table className="w-full min-w-[620px] text-left text-sm">
            <thead className="bg-[#f3f5f2] text-xs text-[#647168]"><tr><th className="px-3 py-2">Experiment arm</th><th className="px-3 py-2">Tickets</th><th className="px-3 py-2">Mean / median</th><th className="px-3 py-2">P90</th><th className="px-3 py-2">Misroute</th><th className="px-3 py-2">Auto / override</th></tr></thead>
            <tbody>{Object.entries(summary.by_arm).map(([arm, metrics]) => <tr key={arm} className="border-t border-[#edf0ec]"><th className="px-3 py-3 capitalize">{arm}</th><td className="px-3 py-3">{metrics.tickets}</td><td className="px-3 py-3">{metrics.mean_resolution_hours ?? "-"}h / {metrics.median_resolution_hours ?? "-"}h</td><td className="px-3 py-3">{metrics.p90_resolution_hours ?? "-"}h</td><td className="px-3 py-3">{formatRate(metrics.misroute_rate)}</td><td className="px-3 py-3">{formatRate(metrics.auto_routed_share)} / {formatRate(metrics.override_rate)}</td></tr>)}</tbody>
          </table>
        </div>
      </>}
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
        <p className="mt-1 text-xs text-[#778078]">Applies to new treatment tickets. Existing tickets are unchanged.</p>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <label className="text-sm font-medium">High confidence
            <input aria-label="High confidence threshold" type="number" min="0.75" max="1" step="0.01" value={thresholds.high_threshold} onChange={(event) => onThresholdChange({ ...thresholds, high_threshold: Number(event.target.value) })} className="mt-1.5 h-10 w-full rounded-md border border-[#d6ded7] px-3" />
          </label>
          <label className="text-sm font-medium">Medium confidence
            <input aria-label="Medium confidence threshold" type="number" min="0.5" max="0.9" step="0.01" value={thresholds.medium_threshold} onChange={(event) => onThresholdChange({ ...thresholds, medium_threshold: Number(event.target.value) })} className="mt-1.5 h-10 w-full rounded-md border border-[#d6ded7] px-3" />
          </label>
        </div>
        <label className="mt-4 flex items-center gap-3 text-sm font-medium">
          <input type="checkbox" checked={thresholds.shadow_mode} onChange={(event) => onThresholdChange({ ...thresholds, shadow_mode: event.target.checked })} className="size-4 accent-[#174c3d]" />
          Shadow mode (model suggestions go to human triage)
        </label>
        {thresholds.medium_threshold >= thresholds.high_threshold && <p className="mt-2 flex items-center gap-2 text-sm text-[#a33f35]"><CircleAlert size={16} />High must be greater than medium.</p>}
        <button disabled={busy || thresholds.medium_threshold >= thresholds.high_threshold} onClick={onSaveThresholds} className="mt-4 h-10 rounded-md bg-[#174c3d] px-4 text-sm font-medium text-white disabled:opacity-50">Save thresholds</button>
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
      <p className="mt-4 text-xs leading-5 text-[#818a83]">{shadowReport?.label ?? "Shadow-mode estimate on synthetic data"}; seeded data is not evidence of a treatment effect.</p>
    </div>
  );
}