import { useEffect, useState } from "react";

type ScenarioName = "conservative" | "planning" | "optimistic";
type Components = {
  routing: number;
  approval: number;
  stuck: number;
  repeat: number;
};
type Calculation = {
  scenario: ScenarioName;
  overlap_percent: number;
  baseline_hours: number;
  components: Components;
  gross_savings_hours: number;
  net_savings_hours: number;
  pilot_result_hours: number;
  pilot_reduction_percent: number;
  desk_wide_result_hours: number;
  pilot_tickets: number;
  other_tickets: number;
  target_hours: number;
  other_tickets_cut_hours: number;
  other_tickets_cut_percent: number;
  overlap_sensitivity: { overlap_percent: number; pilot_result_hours: number }[];
};
type CalculatorData = {
  synthetic: boolean;
  label: string;
  scenario_inputs: Record<ScenarioName, {
    routing_savings_hours: number;
    approval_savings_hours: number;
    stuck_savings_hours: number;
    repeat_savings_hours: number;
    overlap_percent: number;
  }>;
  scenario_labels: Record<ScenarioName, string>;
  calculation: Calculation;
};

const COMPONENTS: { key: keyof Components; label: string }[] = [
  { key: "routing", label: "Routing" },
  { key: "approval", label: "Approval wait" },
  { key: "stuck", label: "Stuck tickets" },
  { key: "repeat", label: "Repeat contacts" },
];

export default function CalculatorPage({ onBack }: { onBack: () => void }) {
  const [data, setData] = useState<CalculatorData | null>(null);
  const [scenario, setScenario] = useState<ScenarioName>("planning");
  const [components, setComponents] = useState<Components>({ routing: 0, approval: 0, stuck: 0, repeat: 0 });
  const [overlap, setOverlap] = useState(20);
  const [targetHours, setTargetHours] = useState(10);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    fetch("/calculator")
      .then(async (response) => {
        const body = await response.json();
        if (!response.ok) throw new Error(body.detail ?? "Could not load calculator assumptions.");
        return body as CalculatorData;
      })
      .then((body) => {
        if (!active) return;
        setData(body);
        setComponents({
          routing: body.scenario_inputs.planning.routing_savings_hours,
          approval: body.scenario_inputs.planning.approval_savings_hours,
          stuck: body.scenario_inputs.planning.stuck_savings_hours,
          repeat: body.scenario_inputs.planning.repeat_savings_hours,
        });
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
    setComponents({
      routing: preset.routing_savings_hours,
      approval: preset.approval_savings_hours,
      stuck: preset.stuck_savings_hours,
      repeat: preset.repeat_savings_hours,
    });
    setOverlap(preset.overlap_percent);
  }

  async function calculate() {
    setBusy(true);
    setError("");
    const params = new URLSearchParams({
      scenario,
      overlap_percent: String(overlap),
      routing_savings_hours: String(components.routing),
      approval_savings_hours: String(components.approval),
      stuck_savings_hours: String(components.stuck),
      repeat_savings_hours: String(components.repeat),
      target_hours: String(targetHours),
    });
    try {
      const response = await fetch(`/calculator?${params.toString()}`);
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail ?? "Could not calculate the estimate.");
      setData(body as CalculatorData);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not calculate the estimate.");
    } finally {
      setBusy(false);
    }
  }

  const result = data?.calculation;
  return (
    <div>
      <div className="mb-5 flex items-center justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-[#477b64]">Planning tool</p>
          <h2 className="mt-1 text-2xl font-semibold tracking-tight">Impact calculator</h2>
        </div>
        <button type="button" onClick={onBack} className="h-9 rounded-lg border border-[#d6ded7] px-3 text-sm font-medium">Back to sign in</button>
      </div>
      <p className="mb-5 rounded-lg border border-[#d6ded7] bg-[#f3f5f2] px-3 py-2 text-sm font-medium text-[#38443b]">Synthetic planning estimates only - not measured impact or evidence.</p>
      {error && <p role="alert" className="mb-4 text-sm text-[#a33f35]">{error}</p>}
      {!data && !error && <p role="status" className="text-sm text-[#647168]">Loading calculator assumptions...</p>}
      {data && <>
        <label className="block text-sm font-medium text-[#38443b]">Planning scenario
          <select aria-label="Planning scenario" value={scenario} onChange={(event) => chooseScenario(event.target.value as ScenarioName)} className="mt-1.5 h-10 w-full rounded-md border border-[#d6ded7] bg-white px-3">
            {Object.entries(data.scenario_labels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <div className="mt-4 space-y-4">
          {COMPONENTS.map(({ key, label }) => (
            <label key={key} className="block text-sm font-medium text-[#38443b]">
              <span className="flex justify-between"><span>{label} savings</span><span>{components[key].toFixed(2)}h</span></span>
              <input aria-label={`${label} savings hours`} type="range" min="0" max="12" step="0.01" value={components[key]} onChange={(event) => setComponents({ ...components, [key]: Number(event.target.value) })} className="mt-2 w-full accent-[#174c3d]" />
            </label>
          ))}
          <label className="block text-sm font-medium text-[#38443b]">
            <span className="flex justify-between"><span>Overlap adjustment</span><span>{overlap}%</span></span>
            <input aria-label="Overlap adjustment" type="range" min="0" max="40" step="1" value={overlap} onChange={(event) => setOverlap(Number(event.target.value))} className="mt-2 w-full accent-[#174c3d]" />
          </label>
          <label className="block text-sm font-medium text-[#38443b]">
            <span className="flex justify-between"><span>Overall target</span><span>{targetHours.toFixed(1)}h</span></span>
            <input aria-label="Overall target hours" type="range" min="5" max="23.26" step="0.1" value={targetHours} onChange={(event) => setTargetHours(Number(event.target.value))} className="mt-2 w-full accent-[#174c3d]" />
          </label>
        </div>
        <button type="button" disabled={busy} onClick={() => void calculate()} className="mt-5 h-10 w-full rounded-md bg-[#174c3d] px-4 text-sm font-medium text-white disabled:opacity-50">{busy ? "Calculating..." : "Calculate estimate"}</button>
        {result && <section aria-live="polite" className="mt-5 rounded-lg border border-[#dce3dc] p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-[#778078]">{data.label}</p>
          <div className="mt-3 grid grid-cols-2 gap-3">
            <div><p className="text-xs text-[#778078]">Gross savings</p><p className="text-lg font-semibold">{result.gross_savings_hours.toFixed(2)}h</p></div>
            <div><p className="text-xs text-[#778078]">After overlap</p><p className="text-lg font-semibold">{result.net_savings_hours.toFixed(2)}h</p></div>
            <div><p className="text-xs text-[#778078]">Pilot result</p><p className="text-lg font-semibold">{result.pilot_result_hours.toFixed(2)}h</p></div>
            <div><p className="text-xs text-[#778078]">Reduction</p><p className="text-lg font-semibold">{result.pilot_reduction_percent.toFixed(1)}%</p></div>
            <div><p className="text-xs text-[#778078]">Desk-wide result</p><p className="text-lg font-semibold">{result.desk_wide_result_hours.toFixed(2)}h</p></div>
            <div><p className="text-xs text-[#778078]">Other {result.other_tickets.toLocaleString()} tickets: cut for {result.target_hours}h</p><p className="text-lg font-semibold">{result.other_tickets_cut_hours.toFixed(2)}h · {result.other_tickets_cut_percent.toFixed(1)}%</p></div>
          </div>
          <h3 className="mt-4 text-sm font-semibold">Overlap sensitivity</h3>
          <ul className="mt-1 flex justify-between text-xs text-[#647168]">{result.overlap_sensitivity.map((item) => <li key={item.overlap_percent}>{item.overlap_percent}%: {item.pilot_result_hours.toFixed(2)}h</li>)}</ul>
        </section>}
      </>}
    </div>
  );
}
