import { useEffect, useState } from "react";
import { apiRequest } from "./api";

type ScenarioName = "conservative" | "planning" | "optimistic";
type ScenarioInputs = {
  m1: number;
  d: number;
  w: number;
  idle: number;
  overlap: number;
};
type Calculation = {
  scenario: ScenarioName;
  overlap_percent: number;
  components: { routing: number; approval: number; idle: number };
  gross_savings_hours: number;
  net_savings_hours: number;
  pilot_result_hours: number;
  pilot_reduction_percent: number;
  desk_pilot_only_result_hours: number;
  desk_rolled_out_result_hours: number;
  desk_wide_misroute_percent: number;
  pilot_tickets: number;
  other_tickets: number;
  target_hours: number;
  other_tickets_cut_percent: number;
  overlap_sensitivity: { overlap_percent: number; pilot_result_hours: number }[];
  approval_dropped_result_hours: number;
  approval_dropped_and_d_halved_result_hours: number;
  commit_result_hours: number;
  stretch_result_hours: number;
  need_to_believe: Record<string, number>;
  removed_wait_per_vpn_ticket?: number;
  funding_floor_per_vpn_before_overlap?: number;
  funding_floor_per_vpn_after_overlap?: number;
  lever_hours_at_swap_threshold_before_overlap?: number;
  lever_hours_at_swap_threshold_after_overlap?: number;
  funding_floor_note?: string;
  lever_funding_status?: Record<string, string>;
};
type CalculatorData = {
  synthetic: boolean;
  label: string;
  scenario_inputs: Record<ScenarioName, ScenarioInputs>;
  scenario_labels: Record<ScenarioName, string>;
  calculation: Calculation;
};

export default function CalculatorPage({ onBack }: { onBack: () => void }) {
  const [data, setData] = useState<CalculatorData | null>(null);
  const [scenario, setScenario] = useState<ScenarioName>("planning");
  const [inputs, setInputs] = useState({
    volume: 3500,
    otherVolume: 8500,
    baselinePilot: 23.26,
    deskBaseline: 17.05,
    m0: 0.396,
    m1: 0.17,
    d: 10,
    recovery: 0.5,
    vpnShare: 0.457,
    w: 4.8,
    idle: 1.2,
    overlap: 20,
    approvalLever: true,
    accessShare: 0.60,
    waitPerAccess: 8.0,
    swapThreshold: 3.5,
  });
  const [targetHours, setTargetHours] = useState(10);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    apiRequest<CalculatorData>("/calculator")
      .then((body) => {
        if (!active) return;
        setData(body);
        setError("");
      })
      .catch((reason: unknown) => {
        if (active) setError(reason instanceof Error ? reason.message : "Could not load calculator assumptions.");
      });
    return () => { active = false; };
  }, []);

  function chooseScenario(value: ScenarioName) {
    setScenario(value);
    if (!data) return;
    const preset = data.scenario_inputs[value];
    setInputs((current) => ({
      ...current,
      m1: preset.m1,
      d: preset.d,
      w: preset.w,
      idle: preset.idle,
      overlap: preset.overlap,
    }));
  }

  async function calculate() {
    setBusy(true);
    setError("");
    const params = new URLSearchParams({
      scenario,
      volume: String(inputs.volume),
      other_volume: String(inputs.otherVolume),
      baseline_pilot_hours: String(inputs.baselinePilot),
      desk_baseline_hours: String(inputs.deskBaseline),
      m0: String(inputs.m0),
      m1: String(inputs.m1),
      d: String(inputs.d),
      recovery_factor: String(inputs.recovery),
      vpn_share: String(inputs.vpnShare),
      w: String(inputs.w),
      idle_ladder_hours: String(inputs.idle),
      overlap_percent: String(inputs.overlap),
      approval_lever: String(inputs.approvalLever),
      target_hours: String(targetHours),
      access_share: String(inputs.accessShare),
      approval_wait_per_access_ticket: String(inputs.waitPerAccess),
      approval_swap_threshold_hours: String(inputs.swapThreshold),
    });
    try {
      setData(await apiRequest<CalculatorData>(`/calculator?${params.toString()}`));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not calculate the estimate.");
    } finally {
      setBusy(false);
    }
  }

  function range(key: keyof typeof inputs, label: string, min: number, max: number, step: number, format = (value: number) => value.toFixed(step < 1 ? 2 : 0)) {
    return (
      <label className="block text-sm font-medium text-[#38443b]" key={key}>
        <span className="flex justify-between"><span>{label}</span><span>{format(Number(inputs[key]))}</span></span>
        <input aria-label={label} type="range" min={min} max={max} step={step} value={Number(inputs[key])}
          onChange={(event) => setInputs({ ...inputs, [key]: Number(event.target.value) })} className="mt-2 w-full accent-[#174c3d]" />
      </label>
    );
  }

  const result = data?.calculation;
  return (
    <div>
      <div className="mb-5 flex items-center justify-between gap-3">
        <div><p className="text-xs font-semibold uppercase text-[#477b64]">Planning tool</p><h2 className="mt-1 text-2xl font-semibold">Impact calculator</h2></div>
        <button type="button" onClick={onBack} className="h-9 rounded-lg border px-3 text-sm">Back</button>
      </div>
      <p className="mb-5 rounded-lg border bg-[#f3f5f2] px-3 py-2 text-sm font-medium">Planning model - placeholders until week-2 probes, not measured impact</p>
      {error && <p role="alert" className="mb-4 text-sm text-red-700">{error}</p>}
      {!data && !error && <p role="status">Loading calculator assumptions...</p>}
      {data && <>
        <div className="grid grid-cols-3 gap-2">
          {(["conservative", "planning", "optimistic"] as ScenarioName[]).map((name) =>
            <button key={name} type="button" onClick={() => chooseScenario(name)}
              className={`h-10 rounded-md border text-sm ${scenario === name ? "bg-[#174c3d] text-white" : "bg-white"}`}>
              {data.scenario_labels[name]}
            </button>)}
        </div>
        <div className="mt-5 space-y-4">
          {range("volume", "Pilot volume", 1, 10000, 100)}
          {range("otherVolume", "Other-ticket volume", 1, 20000, 100)}
          {range("baselinePilot", "Pilot baseline hours", 1, 40, 0.01)}
          {range("deskBaseline", "Desk baseline hours", 1, 40, 0.01)}
          {range("m0", "Baseline misroute m0", 0, 1, 0.001)}
          {range("m1", "Planning misroute m1", 0, 1, 0.001)}
          {range("d", "Misroute extra cost d", 0, 100, 0.1, (v) => `${v.toFixed(1)}h`)}
          {range("recovery", "Recovery factor", 0, 1, 0.05)}
          {range("vpnShare", "VPN share", 0, 1, 0.001)}
          {range("w", "Approval wait per VPN ticket", 0, 20, 0.1, (v) => `${v.toFixed(1)}h`)}
          {range("idle", "Idle-ladder hours", 0, 10, 0.1, (v) => `${v.toFixed(1)}h`)}
          {range("overlap", "Overlap adjustment", 0, 40, 1, (v) => `${v.toFixed(0)}%`)}
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={inputs.approvalLever} onChange={(event) => setInputs({ ...inputs, approvalLever: event.target.checked })} />VPN approval lever on</label>
          {range("accessShare", "VPN access-ticket share", 0, 1, 0.01)}
          {range("waitPerAccess", "Approval wait per access ticket", 0, 30, 0.1, (v) => `${v.toFixed(1)}h`)}
          {range("swapThreshold", "Approval swap threshold", 0, 20, 0.1, (v) => `${v.toFixed(1)}h`)}
          <label className="block text-sm"><span className="flex justify-between"><span>Overall target</span><span>{targetHours.toFixed(1)}h</span></span>
            <input aria-label="Overall target hours" type="range" min="5" max="23.26" step="0.1" value={targetHours} onChange={(event) => setTargetHours(Number(event.target.value))} className="mt-2 w-full" />
          </label>
        </div>
        <button type="button" disabled={busy} onClick={() => void calculate()} className="mt-5 h-10 w-full rounded-md bg-[#174c3d] text-white">{busy ? "Calculating..." : "Calculate estimate"}</button>
        {result && <section aria-live="polite" className="mt-5 rounded-lg border p-4">
          <p className="text-xs font-semibold">{data.label}</p>
          <div className="mt-3 grid grid-cols-2 gap-3">
            <div><p className="text-xs">Routing / approval / idle</p><p className="text-lg font-semibold">{result.components.routing.toFixed(1)} / {result.components.approval.toFixed(1)} / {result.components.idle.toFixed(1)}h</p></div>
            <div><p className="text-xs">Gross / net</p><p className="text-lg font-semibold">{result.gross_savings_hours.toFixed(1)} / {result.net_savings_hours.toFixed(1)}h</p></div>
            <div><p className="text-xs">Pilot result</p><p className="text-lg font-semibold">{result.pilot_result_hours.toFixed(1)}h ({result.pilot_reduction_percent.toFixed(0)}%)</p></div>
            <div><p className="text-xs">Desk pilot-only / rolled-out</p><p className="text-lg font-semibold">{result.desk_pilot_only_result_hours.toFixed(1)} / {result.desk_rolled_out_result_hours.toFixed(1)}h</p></div>
            <div><p className="text-xs">Other-ticket cut</p><p className="text-lg font-semibold">{result.other_tickets_cut_percent.toFixed(0)}%</p></div>
            <div><p className="text-xs">Desk-wide misroute</p><p className="text-lg font-semibold">{result.desk_wide_misroute_percent.toFixed(1)}%</p></div>
          </div>
          <h3 className="mt-4 font-semibold">Sensitivity</h3>
          <ul className="text-sm">{result.overlap_sensitivity.map((row) => <li key={row.overlap_percent}>{row.overlap_percent}%: {row.pilot_result_hours.toFixed(1)}h</li>)}</ul>
          <h3 className="mt-4 font-semibold">Lines</h3>
          <p className="text-sm">Approval dropped: {result.approval_dropped_result_hours.toFixed(1)}h · approval dropped and d halved: {result.approval_dropped_and_d_halved_result_hours.toFixed(1)}h</p>
          <p className="text-sm">Commit: {result.commit_result_hours.toFixed(1)}h · Stretch: {result.stretch_result_hours.toFixed(1)}h</p>
          <h3 className="mt-4 font-semibold">What we need to believe</h3>
          <ul className="text-sm">
            <li>Routing alone, no overlap/recovery: {result.need_to_believe.routing_only_no_overlap_no_recovery.toFixed(0)}h d</li>
            <li>Routing alone with overlap/recovery: {result.need_to_believe.routing_only_with_overlap_and_recovery.toFixed(0)}h d</li>
            <li>All levers: {result.need_to_believe.all_levers_with_overlap_and_recovery.toFixed(0)}h d</li>
            <li>Fitted-line bound: {result.need_to_believe.fitted_line_bound.toFixed(0)}h d</li>
          </ul>
          <h3 className="mt-4 font-semibold">Funding reconciliation</h3>
          <p className="text-sm">Removed wait / VPN ticket: {(result.removed_wait_per_vpn_ticket ?? 0).toFixed(2)}h · floor before overlap: {(result.funding_floor_per_vpn_before_overlap ?? 0).toFixed(2)}h · after overlap: {(result.funding_floor_per_vpn_after_overlap ?? 0).toFixed(2)}h</p>
          <p className="text-sm">{result.funding_floor_note ?? "Funding-floor reconciliation is loading."}</p>
          <p className="text-sm">Lever at threshold: {(result.lever_hours_at_swap_threshold_before_overlap ?? 0).toFixed(2)}h before overlap / {(result.lever_hours_at_swap_threshold_after_overlap ?? 0).toFixed(2)}h after.</p>
          <p className="text-sm">Lever status: {Object.entries(result.lever_funding_status ?? {}).map(([name, status]) => `${name} ${status}`).join(" · ")}</p>
        </section>}
      </>}
    </div>
  );
}
