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
    />);
    expect(screen.getByText("Synthetic data - no real accuracy or effect is claimed")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "SCALE" })).toBeInTheDocument();
    expect(screen.getByText("Pass · primary resolution")).toBeInTheDocument();
    expect(screen.getByText("Pass · target 90%")).toBeInTheDocument();
    expect(screen.getAllByText("Pass · target 75%")).toHaveLength(1);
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
    />);
    fireEvent.click(screen.getByLabelText("Shadow mode (model suggestions go to human triage)"));
    expect(onThresholdChange).toHaveBeenCalledWith({ high_threshold: 0.9, medium_threshold: 0.75, shadow_mode: false });
    fireEvent.click(screen.getByRole("button", { name: "Save thresholds" }));
    expect(onSaveThresholds).toHaveBeenCalledOnce();
  });
});