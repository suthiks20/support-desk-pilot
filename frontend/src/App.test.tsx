import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";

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
    fireEvent.click(screen.getByRole("button", { name: "Submit ticket" }));
    expect(await screen.findByText("Ticket #41 was submitted.")).toBeInTheDocument();
    const submitCall = fetchMock.mock.calls.find(([url, init]) => url === "/tickets" && init?.method === "POST");
    expect(JSON.parse(String(submitCall?.[1]?.body))).toEqual({
      category: "Other / unclear",
      title: "Cannot open the portal",
      description: "The portal does not load for me.",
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
    fireEvent.click(screen.getByRole("button", { name: "Submit ticket" }));
    expect(await screen.findByText("Ticket #52 was submitted.")).toBeInTheDocument();
    const submitCall = fetchMock.mock.calls.find(([url, init]) => url === "/tickets" && init?.method === "POST");
    expect(JSON.parse(String(submitCall?.[1]?.body))).toMatchObject({
      need_answer: "VPN access",
      affected_answer: "My account",
      blocked_answer: "yes",
      access_request_confirmed: "not_sure",
    });
  });

  it("shows a useful message when credentials are rejected", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false }));
    render(<App />);
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "unknown" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "wrong" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Sign-in failed"));
  });
});