import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";

describe("pilot sign-in", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows the signed-in role after a successful login", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ access_token: "token", user: { display_name: "Demo Resolver", role: "resolver" } }),
    }));
    render(<App />);
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "demo_resolver" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "demo-password" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByRole("status")).toHaveTextContent("Demo Resolver");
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