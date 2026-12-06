import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import AnalystAdminPanel from "./AnalystAdminPanel";
import EmployeePortal from "./EmployeePortal";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const employeeSession = {
  access_token: "test-token",
  user: { display_name: "Synthetic Employee", role: "employee", experiment_arm: "treatment" },
};

function renderAdmin(overrides: Partial<ComponentProps<typeof AnalystAdminPanel>> = {}) {
  return render(<AnalystAdminPanel
    role="analyst"
    summary={null}
    decision={null}
    shadowReport={null}
    thresholds={null}
    auditEvents={[]}
    busy={false}
    onThresholdChange={() => {}}
    onSaveThresholds={() => {}}
    stuckThresholds={null}
    onStuckThresholdChange={() => {}}
    onSaveStuckThresholds={() => {}}
    {...overrides}
  />);
}

describe("workflow controls", () => {
  it("submits a single employee clarification answer", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) => {
      if (url === "/intake/start") {
        return Promise.resolve({ ok: true, json: async () => ({ event_id: 17, experiment_arm: "treatment" }) });
      }
      if (url === "/tickets") {
        return Promise.resolve({
          ok: true,
          json: async () => [{
            id: 9,
            category: "Other / unclear",
            title: "Access problem",
            status: "clarifying",
            status_message: "Please add one detail.",
            experiment_arm: "treatment",
            approval_status: null,
            assigned_team: "Network Access",
            confidence: 0.8,
            confidence_band: "medium",
            parent_ticket_id: null,
            csat_score: null,
            reopened_at: null,
            clarification_question: "What is the key detail for Network Access?",
          }],
        });
      }
      if (url === "/tickets/9/clarify") {
        return Promise.resolve({ ok: true, json: async () => ({}) });
      }
      return Promise.resolve({ ok: true, json: async () => ({}) });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<EmployeePortal session={employeeSession} onSignOut={() => {}} />);

    expect(await screen.findByText("What is the key detail for Network Access?")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Clarification answer for ticket 9"), {
      target: { value: "VPN client fails at login" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send clarification" }));

    expect(await screen.findByText("Clarification submitted for ticket #9.")).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([url]) => url === "/tickets/9/clarify");
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ answer: "VPN client fails at login" });
  });

  it("exposes the scenario selector and reports the selected scenario", () => {
    const onScenarioChange = vi.fn();
    renderAdmin({ onScenarioChange });
    fireEvent.change(screen.getByLabelText("Analytics scenario"), { target: { value: "pilot" } });
    expect(onScenarioChange).toHaveBeenCalledWith("pilot");
  });

  it("shows a week-6 gate result with threshold requirements", () => {
    renderAdmin({
      week6Gate: {
        passed: false,
        coverage: 0.28,
        precision: 0.89,
        evaluated_tickets: 100,
        high_band_tickets: 28,
        minimum_coverage: 0.30,
        minimum_precision: 0.90,
      },
    });
    const gate = screen.getByRole("region", { name: "Week-6 routing gate" });
    expect(gate).toHaveTextContent("NOT PASSED");
    expect(gate).toHaveTextContent("28.0%");
    expect(gate).toHaveTextContent("89.0%");
  });

  it("submits urgent and treatment-only device and VPN details", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string, init?: RequestInit) => {
      if (url === "/intake/start") {
        return Promise.resolve({ ok: true, json: async () => ({ event_id: 17, experiment_arm: "treatment" }) });
      }
      if (url === "/tickets" && init?.method === "POST") {
        return Promise.resolve({
          ok: true,
          json: async () => ({ id: 22, category: "VPN access", title: "VPN fails", status: "triage" }),
        });
      }
      return Promise.resolve({ ok: true, json: async () => [] });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<EmployeePortal session={employeeSession} onSignOut={() => {}} />);

    fireEvent.change(screen.getByLabelText("Short title"), { target: { value: "VPN fails" } });
    fireEvent.click(screen.getByLabelText("Urgent / outage?"));
    fireEvent.change(screen.getByLabelText("What do you need help with?"), { target: { value: "VPN access" } });
    fireEvent.change(screen.getByLabelText("What is affected?"), { target: { value: "Work laptop" } });
    fireEvent.change(screen.getByLabelText("Are you blocked?"), { target: { value: "yes" } });
    fireEvent.change(screen.getByLabelText("Is this a request for access or a permission change?"), {
      target: { value: "no" },
    });
    fireEvent.change(screen.getByLabelText("Device type (optional)"), { target: { value: "Laptop" } });
    fireEvent.change(screen.getByLabelText("Operating system (optional)"), { target: { value: "Windows" } });
    fireEvent.change(screen.getByLabelText("VPN client version (optional)"), { target: { value: "5.2.1" } });
    fireEvent.change(screen.getByLabelText("VPN error text (optional)"), { target: { value: "Connection timed out" } });
    fireEvent.change(screen.getByLabelText("Description"), { target: { value: "VPN login fails during the morning." } });
    await waitFor(() => expect(screen.getByRole("button", { name: "Submit ticket" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Submit ticket" }));

    await screen.findByText("Ticket #22 was submitted.");
    const call = fetchMock.mock.calls.find(([url, init]) => url === "/tickets" && init?.method === "POST");
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      is_urgent: true,
      device_type: "Laptop",
      os_name: "Windows",
      vpn_client_version: "5.2.1",
      vpn_error_text: "Connection timed out",
    });
  });
});
