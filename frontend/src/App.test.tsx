import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import AnalystAdminPanel from "./AnalystAdminPanel";

describe("employee ticket portal", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("shows the three intake questions for a treatment employee", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string) => {
      if (url === "/auth/login") {
        return Promise.resolve({
          ok: true,
          json: async () => ({ access_token: "token", user: { display_name: "Demo Employee", role: "employee", experiment_arm: "treatment" } }),
        });
      }
      if (url === "/intake/start") {
        return Promise.resolve({ ok: true, json: async () => ({ event_id: 17, experiment_arm: "treatment" }) });
      }
      return Promise.resolve({ ok: true, json: async () => [] });
    }));
    render(<App />);
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "demo_employee" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "demo-password" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByRole("heading", { name: "Raise a request" })).toBeInTheDocument();
    expect(screen.getByLabelText("What do you need help with?")).toBeInTheDocument();
    expect(screen.getByLabelText("What is affected?")).toBeInTheDocument();
    expect(screen.getByLabelText("Are you blocked?")).toBeInTheDocument();
    expect(screen.getByLabelText("Is this a request for access or a permission change?")).toBeInTheDocument();
    expect(screen.getByLabelText("Urgent / outage?")).toBeInTheDocument();
    expect(screen.getByLabelText("Device type (optional)")).toBeInTheDocument();
    expect(screen.getByLabelText("Operating system (optional)")).toBeInTheDocument();
    expect(screen.getByLabelText("VPN client version (optional)")).toBeInTheDocument();
    expect(screen.getByLabelText("VPN error text (optional)")).toBeInTheDocument();
  });

  it("submits control tickets without treatment questions", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string, init?: RequestInit) => {
      if (url === "/auth/login") {
        return Promise.resolve({
          ok: true,
          json: async () => ({ access_token: "token", user: { display_name: "Control Employee", role: "employee", experiment_arm: "control" } }),
        });
      }
      if (url === "/intake/start") {
        return Promise.resolve({ ok: true, json: async () => ({ event_id: 17, experiment_arm: "control" }) });
      }
      if (url === "/tickets" && init?.method === "POST") {
        return Promise.resolve({
          ok: true,
          json: async () => ({ id: 41, category: "Other / unclear", title: "Cannot open the portal", status: "assigned", status_message: "Your request has been sent to the support team shown below.", experiment_arm: "control", assigned_team: "General Service Desk", confidence: null, confidence_band: "control", created_at: "2026-12-04T10:00:00Z" }),
        });
      }
      return Promise.resolve({ ok: true, json: async () => [] });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "control_employee" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "demo-password" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    await screen.findByRole("heading", { name: "Raise a request" });
    expect(screen.queryByLabelText("What do you need help with?")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Short title"), { target: { value: "Cannot open the portal" } });
    fireEvent.change(screen.getByLabelText("Description"), { target: { value: "The portal does not load for me." } });
    await waitFor(() => expect(screen.getByRole("button", { name: "Submit ticket" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Submit ticket" }));
    expect(await screen.findByText("Ticket #41 was submitted.")).toBeInTheDocument();
    const submitCall = fetchMock.mock.calls.find(([url, init]) => url === "/tickets" && init?.method === "POST");
    expect(JSON.parse(String(submitCall?.[1]?.body))).toEqual({
      category: "Other / unclear",
      title: "Cannot open the portal",
      description: "The portal does not load for me.",
      intake_event_id: 17,
    });
  });

  it("submits the treatment access answer with the intake", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string, init?: RequestInit) => {
      if (url === "/auth/login") {
        return Promise.resolve({
          ok: true,
          json: async () => ({ access_token: "token", user: { display_name: "Treatment Employee", role: "employee", experiment_arm: "treatment" } }),
        });

        it("shows a team-specific clarification card and submits one answer", async () => {
          const fetchMock = vi.fn().mockImplementation((url: string, init?: RequestInit) => {
            if (url === "/auth/login") {
              return Promise.resolve({
                ok: true,
                json: async () => ({ access_token: "token", user: { display_name: "Treatment Employee", role: "employee", experiment_arm: "treatment" } }),
              });
            }
            if (url === "/intake/start") {
              return Promise.resolve({ ok: true, json: async () => ({ event_id: 18, experiment_arm: "treatment" }) });
            }
            if (url === "/tickets" && init?.method === "POST") {
              return Promise.resolve({ ok: true, json: async () => ({ ticket_id: 9, status: "assigned" }) });
            }
            if (url === "/tickets") {
              return Promise.resolve({
                ok: true,
                json: async () => [{
                  id: 9, category: "Other / unclear", title: "Access problem", status: "clarifying",
                  status_message: "Please clarify", experiment_arm: "treatment", approval_status: null,
                  assigned_team: "Network Access", confidence: 0.8, confidence_band: "medium",
                  parent_ticket_id: null, csat_score: null, reopened_at: null,
                  clarification_question: "What is the most important detail for Network Access to know?",
                }],
              });
            }
            if (url === "/tickets/9/clarify" && init?.method === "POST") {
              return Promise.resolve({ ok: true, json: async () => ({ ticket_id: 9, status: "assigned", status_message: "Routed" }) });
            }
            return Promise.resolve({ ok: true, json: async () => [] });
          });
          vi.stubGlobal("fetch", fetchMock);
          render(<App />);
          fireEvent.change(screen.getByLabelText("Username"), { target: { value: "treatment_employee" } });
          fireEvent.change(screen.getByLabelText("Password"), { target: { value: "demo-password" } });
          fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
          expect(await screen.findByText("What is the most important detail for Network Access to know?")).toBeInTheDocument();
          fireEvent.change(screen.getByLabelText("Clarification answer for ticket 9"), { target: { value: "VPN client fails at login" } });
          fireEvent.click(screen.getByRole("button", { name: "Send clarification" }));
          expect(await screen.findByText("Clarification submitted for ticket #9.")).toBeInTheDocument();
          const clarifyCall = fetchMock.mock.calls.find(([url]) => url === "/tickets/9/clarify");
          expect(JSON.parse(String(clarifyCall?.[1]?.body))).toEqual({ answer: "VPN client fails at login" });
        });
      }
      if (url === "/intake/start") {
        return Promise.resolve({ ok: true, json: async () => ({ event_id: 18, experiment_arm: "treatment" }) });
      }
      if (url === "/tickets" && init?.method === "POST") {
        return Promise.resolve({
          ok: true,
          json: async () => ({ id: 52, category: "VPN access", title: "Permission update", status: "triage", status_message: "Waiting for triage.", experiment_arm: "treatment", assigned_team: null, approval_status: "pending", confidence: null, confidence_band: "low", created_at: "2026-12-04T10:00:00Z" }),
        });
      }
      return Promise.resolve({ ok: true, json: async () => [] });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "treatment_employee" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "demo-password" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    await screen.findByRole("heading", { name: "Raise a request" });
    fireEvent.change(screen.getByLabelText("Short title"), { target: { value: "Permission update" } });
    fireEvent.change(screen.getByLabelText("What do you need help with?"), { target: { value: "VPN access" } });
    fireEvent.change(screen.getByLabelText("What is affected?"), { target: { value: "My account" } });
    fireEvent.change(screen.getByLabelText("Are you blocked?"), { target: { value: "yes" } });
    fireEvent.change(screen.getByLabelText("Is this a request for access or a permission change?"), { target: { value: "not_sure" } });
    fireEvent.change(screen.getByLabelText("Description"), { target: { value: "Please check the synthetic access request." } });
    await waitFor(() => expect(screen.getByRole("button", { name: "Submit ticket" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Submit ticket" }));
    expect(await screen.findByText("Ticket #52 was submitted.")).toBeInTheDocument();
    const submitCall = fetchMock.mock.calls.find(([url, init]) => url === "/tickets" && init?.method === "POST");
    expect(JSON.parse(String(submitCall?.[1]?.body))).toMatchObject({
      need_answer: "VPN access",
      affected_answer: "My account",
      blocked_answer: "yes",
      access_request_confirmed: "not_sure",
      intake_event_id: 18,
    });
  });

  it("lets an employee rate and reopen a closed ticket", async () => {
    let ticket = {
      id: 81,
      category: "Other / unclear",
      title: "Closed synthetic ticket",
      status: "closed",
      status_message: "Your request has been marked as resolved.",
      experiment_arm: "control",
      approval_status: null,
      assigned_team: "Endpoint Support",
      confidence: null,
      confidence_band: "control",
      parent_ticket_id: null,
      csat_score: null as number | null,
      reopened_at: null as string | null,
    };
    vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string, init?: RequestInit) => {
      if (url === "/auth/login") {
        return Promise.resolve({
          ok: true,
          json: async () => ({ access_token: "token", user: { display_name: "Feedback Employee", role: "employee", experiment_arm: "control" } }),
        });
      }
      if (url === "/intake/start") {
        return Promise.resolve({ ok: true, json: async () => ({ event_id: 81, experiment_arm: "control" }) });
      }
      if (url === "/tickets" && init?.method !== "POST") {
        return Promise.resolve({ ok: true, json: async () => [ticket] });
      }
      if (url === "/tickets/81/csat") {
        ticket = { ...ticket, csat_score: JSON.parse(String(init?.body)).score };
        return Promise.resolve({ ok: true, json: async () => ({}) });
      }
      if (url === "/tickets/81/reopen") {
        ticket = { ...ticket, status: "assigned", status_message: "Your request has been reopened.", reopened_at: "2026-12-04T10:00:00Z" };
        return Promise.resolve({ ok: true, json: async () => ({}) });
      }
      return Promise.resolve({ ok: true, json: async () => ({}) });
    }));
    render(<App />);
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "feedback_employee" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "demo-password" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByText("Closed synthetic ticket")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Submit CSAT" }));
    expect(await screen.findByText("Thanks for rating ticket #81.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Your rating: 4/5")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Reopen ticket" }));
    expect(await screen.findByText("Ticket #81 was reopened.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Your request has been reopened.")).toBeInTheDocument());
  });

  it("shows deck-calibrated calculator values and applies slider changes", async () => {
    const makeReport = (pilotResult: number) => ({
      synthetic: true,
      label: "Deck-calibrated planning model - not measured impact",
      baseline_hours: 23.26,
      scenario_inputs: {
        conservative: { m1: 0.20, d: 6, w: 2.4, idle: 0.5, overlap: 20 },
        planning: { m1: 0.17, d: 10, w: 4.8, idle: 1.2, overlap: 20 },
        optimistic: { m1: 0.12, d: 20, w: 7, idle: 2.4, overlap: 20 },
      },
      scenario_labels: { conservative: "Conservative (20% / 6h)", planning: "Planning (15% / 10h)", optimistic: "Optimistic" },
      calculation: {
        scenario: "planning",
        overlap_percent: 20,
        baseline_hours: 23.26,
        components: { routing: 3.1, approval: 2.2, idle: 1.2 },
        gross_savings_hours: 6.5,
        net_savings_hours: 5.2,
        pilot_result_hours: pilotResult,
        pilot_reduction_percent: 21.46,
        desk_pilot_only_result_hours: 15.5,
        desk_rolled_out_result_hours: 13.2,
        desk_wide_misroute_percent: 17.8,
        pilot_tickets: 3500,
        other_tickets: 8500,
        target_hours: 10,
        other_tickets_cut_hours: 16.66,
        other_tickets_cut_percent: 71.64,
        overlap_sensitivity: [
          { overlap_percent: 0, pilot_result_hours: 16.8 },
          { overlap_percent: 20, pilot_result_hours: 18.1 },
          { overlap_percent: 40, pilot_result_hours: 19.4 },
        ],
        approval_dropped_result_hours: 19.8,
        approval_dropped_and_d_halved_result_hours: 21.1,
        commit_result_hours: 19.8,
        stretch_result_hours: 16.3,
        need_to_believe: {
          routing_only_no_overlap_no_recovery: 59,
          routing_only_with_overlap_and_recovery: 53,
          all_levers_with_overlap_and_recovery: 42,
          fitted_line_bound: 49,
        },
      },
    });
    const fetchMock = vi.fn().mockImplementation((url: string) => Promise.resolve({
      ok: true,
      json: async () => makeReport(url.includes("overlap_percent=0") ? 16.8 : 18.1),
    }));
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Open impact calculator" }));
    expect(await screen.findByRole("heading", { name: "Impact calculator" })).toBeInTheDocument();
    expect((await screen.findAllByText(/18\.1h/)).length).toBeGreaterThan(0);
    expect(screen.getByText("0%: 16.8h")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Overlap adjustment"), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Calculate estimate" }));
    await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => String(url).includes("overlap_percent=0"))).toBe(true));
    expect((await screen.findAllByText(/16\.8h/)).length).toBeGreaterThan(0);
  });

  it("shows a useful message when credentials are rejected", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false }));
    render(<App />);
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "unknown" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "wrong" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Sign-in failed"));
  });

  it("labels the analyst report synthetic and shows confidence gate results", () => {
    render(<AnalystAdminPanel
      role="analyst"
      summary={null}
      decision={{
        verdict: "SCALE",
        rules: { primary_resolution: true, primary_misroute: true, reopen_guardrail: true },
        failed_rules: [],
        resolution_mean_difference_ci: { estimate: -3, lower: -5, upper: -1 },
        reopen_difference_ci: { estimate: 0.01, lower: -0.01, upper: 0.02 },
      }}
      shadowReport={{
        label: "Shadow-mode estimate on synthetic data",
        holdout_size: 720,
        overall_accuracy: 0.70,
        bands: {
          high: { share: 0.05, holdout_precision: 0.92, minimum_precision: 0.9, passes: true },
          medium: { share: 0.3, holdout_precision: 0.8, minimum_precision: 0.75, passes: true },
          low: { share: 0.65, holdout_precision: 0.55, minimum_precision: null, passes: null },
        },
      }}
      thresholds={null}
      auditEvents={[]}
      busy={false}
      onThresholdChange={() => {}}
      onSaveThresholds={() => {}}
      stuckThresholds={null}
      onStuckThresholdChange={() => {}}
      onSaveStuckThresholds={() => {}}
      week6Gate={{ passed: false, coverage: 0.2, precision: 0.8, evaluated_tickets: 100, high_band_tickets: 20, minimum_coverage: 0.3, minimum_precision: 0.9 }}
    />);
    expect(screen.getByText("Synthetic data - no real accuracy or effect is claimed")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "SCALE" })).toBeInTheDocument();
    expect(screen.getByText("Pass · primary resolution")).toBeInTheDocument();
    expect(screen.getByText("Pass · target 90%")).toBeInTheDocument();
    expect(screen.getAllByText("Pass · target 75%")).toHaveLength(1);
    expect(screen.getByRole("region", { name: "Week-6 routing gate" })).toHaveTextContent("NOT PASSED");
  });

  it("lets the admin change shadow mode", () => {
    const onThresholdChange = vi.fn();
    const onSaveThresholds = vi.fn();
    render(<AnalystAdminPanel
      role="admin"
      summary={null}
      decision={null}
      shadowReport={null}
      thresholds={{ high_threshold: 0.9, medium_threshold: 0.75, shadow_mode: true }}
      auditEvents={[]}
      busy={false}
      onThresholdChange={onThresholdChange}
      onSaveThresholds={onSaveThresholds}
      stuckThresholds={null}
      onStuckThresholdChange={() => {}}
      onSaveStuckThresholds={() => {}}
      workflowSettings={{ clarification_timeout_minutes: 120, triage_weekly_capacity_minutes: 1200 }}
    />);
    fireEvent.click(screen.getByLabelText("Shadow mode (model suggestions go to human triage)"));
    expect(onThresholdChange).toHaveBeenCalledWith({ high_threshold: 0.9, medium_threshold: 0.75, shadow_mode: false });
    fireEvent.click(screen.getByRole("button", { name: "Save thresholds" }));
    expect(onSaveThresholds).toHaveBeenCalledOnce();
    expect(screen.getByLabelText("Clarification timeout minutes")).toBeInTheDocument();
    expect(screen.getByLabelText("Weekly triage capacity minutes")).toBeInTheDocument();
  });
});