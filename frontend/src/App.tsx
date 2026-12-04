import { useEffect, useState } from "react";
import { ArrowUpRight, CircleCheck, LifeBuoy, LockKeyhole, LogOut, RefreshCw, Send } from "lucide-react";
import StaffWorkspace from "./StaffWorkspace";

type Session = {
  access_token: string;
  user: { display_name: string; role: string; team?: string | null; experiment_arm?: string | null };
};

type PilotTicket = {
  id: number;
  category: string;
  title: string;
  status: string;
  status_message: string;
  experiment_arm: string;
  approval_status: string | null;
  assigned_team: string | null;
  confidence: number | null;
  confidence_band: string | null;
  created_at: string;
};

export default function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [tickets, setTickets] = useState<PilotTicket[]>([]);
  const [ticketError, setTicketError] = useState("");
  const [ticketMessage, setTicketMessage] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [category, setCategory] = useState("Other / unclear");
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    if (!session || session.user.role !== "employee") return;
    const accessToken = session.access_token;
    let active = true;

    async function refreshTickets() {
      try {
        const response = await fetch("/tickets", {
          headers: { Authorization: `Bearer ${accessToken}` },
        });
        if (!response.ok) throw new Error("Could not load your tickets.");
        const data = (await response.json()) as PilotTicket[];
        if (active) {
          setTickets(data);
          setTicketError("");
        }
      } catch (reason) {
        if (active) setTicketError(reason instanceof Error ? reason.message : "Could not load your tickets.");
      }
    }

    void refreshTickets();
    const timer = window.setInterval(() => void refreshTickets(), 15000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [session, refreshKey]);

  async function handleLogin(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    const form = new FormData(event.currentTarget);
    try {
      const response = await fetch("/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: form.get("username"), password: form.get("password") }),
      });
      if (!response.ok) throw new Error("Sign-in failed. Check your username and password.");
      setSession((await response.json()) as Session);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to sign in.");
    } finally {
      setBusy(false);
    }
  }

  async function handleTicketSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!session) return;
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const isTreatment = session.user.experiment_arm === "treatment";
    const payload: Record<string, string> = {
      category,
      title: String(form.get("title") ?? ""),
      description: String(form.get("description") ?? ""),
    };
    if (isTreatment) {
      payload.need_answer = String(form.get("need_answer") ?? "");
      payload.affected_answer = String(form.get("affected_answer") ?? "");
      payload.blocked_answer = String(form.get("blocked_answer") ?? "");
      payload.access_request_confirmed = String(form.get("access_request_confirmed") ?? "");
    }
    setSubmitting(true);
    setTicketError("");
    setTicketMessage("");
    try {
      const response = await fetch("/tickets", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${session.access_token}`,
        },
        body: JSON.stringify(payload),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(body.detail ?? "Your ticket could not be submitted.");
      }
      const ticket = (await response.json()) as PilotTicket;
      setTickets((current) => [ticket, ...current.filter((item) => item.id !== ticket.id)]);
      setTicketMessage(`Ticket #${ticket.id} was submitted.`);
      setCategory("Other / unclear");
      formElement.reset();
    } catch (reason) {
      setTicketError(reason instanceof Error ? reason.message : "Your ticket could not be submitted.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="min-h-screen bg-[#f3f5f2] text-[#202923]">
      <header className="mx-auto flex max-w-7xl items-center justify-between px-6 py-6 lg:px-10">
        <div className="flex items-center gap-3">
          <div className="grid size-10 place-items-center rounded-xl bg-[#174c3d] text-white"><LifeBuoy size={21} /></div>
          <span className="font-semibold tracking-tight">Support Desk <span className="font-normal text-[#7b847e]">/ Pilot</span></span>
        </div>
        <span className="inline-flex items-center gap-2 rounded-full border border-[#d4ded6] bg-white/70 px-3 py-1.5 text-xs font-medium text-[#526158]"><span className="size-1.5 rounded-full bg-[#d68d36]" /> Synthetic environment</span>
      </header>

      <section className="mx-auto grid max-w-7xl gap-12 px-6 pb-16 pt-8 lg:grid-cols-[1.05fr_0.95fr] lg:items-center lg:px-10 lg:pt-14">
        <div className="max-w-2xl">
          <p className="mb-5 text-xs font-bold uppercase tracking-[0.16em] text-[#477b64]">Employee support · Routing pilot</p>
          <h1 className="max-w-xl text-5xl font-semibold leading-[1.04] tracking-tight sm:text-6xl">A clearer path to getting unstuck.</h1>
          <p className="mt-6 max-w-lg text-lg leading-8 text-[#647168]">A support experience built around the issue, not just the category. Every route stays visible to the people who can help.</p>
          <div className="mt-10 flex items-start gap-3 border-l-2 border-[#80a58f] pl-4 text-sm leading-6 text-[#657169]">
            <CircleCheck size={18} className="mt-1 shrink-0 text-[#477b64]" />
            <p>All activity and results in this pilot use synthetic data. Estimates are for shadow-mode evaluation only.</p>
          </div>
        </div>

        <section className="w-full max-w-md justify-self-center rounded-2xl border border-[#dce3dc] bg-white p-7 shadow-[0_20px_60px_-45px_rgba(29,66,47,0.5)] lg:justify-self-end">
          {session?.user.role === "employee" ? (
            <div>
              <div className="mb-6 flex items-start justify-between gap-3">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wide text-[#477b64]">Employee portal</p>
                  <h2 className="mt-1 text-2xl font-semibold tracking-tight">Raise a request</h2>
                  <p className="mt-1 text-sm text-[#69756c]">Signed in as {session.user.display_name}</p>
                </div>
                <button type="button" title="Sign out" aria-label="Sign out" onClick={() => { setSession(null); setTickets([]); }} className="grid size-9 shrink-0 place-items-center rounded-lg border border-[#d6ded7] text-[#526158] hover:bg-[#f3f5f2]"><LogOut size={17} /></button>
              </div>

              <div className="mb-5 flex items-center justify-between rounded-lg bg-[#edf3ee] px-3 py-2.5 text-sm">
                <span className="text-[#526158]">Pilot assignment</span>
                <span className="font-semibold capitalize text-[#245640]">{session.user.experiment_arm ?? "pending"}</span>
              </div>

              <form className="space-y-4" onSubmit={handleTicketSubmit}>
                <label className="block text-sm font-medium text-[#38443b]">Category
                  <select name="category" value={category} onChange={(event) => setCategory(event.target.value)} className="mt-1.5 h-11 w-full rounded-lg border border-[#d6ded7] bg-white px-3 outline-none focus:border-[#4e8767] focus:ring-2 focus:ring-[#4e8767]/15">
                    <option>Other / unclear</option>
                    <option>VPN access</option>
                  </select>
                </label>
                <label className="block text-sm font-medium text-[#38443b]">Short title
                  <input name="title" required minLength={3} maxLength={180} className="mt-1.5 h-11 w-full rounded-lg border border-[#d6ded7] bg-white px-3 outline-none focus:border-[#4e8767] focus:ring-2 focus:ring-[#4e8767]/15" placeholder="For example, VPN disconnects" />
                </label>
                {session.user.experiment_arm === "treatment" && (
                  <div className="space-y-4 border-l-2 border-[#80a58f] pl-3">
                    <label className="block text-sm font-medium text-[#38443b]">What do you need help with?
                      <input name="need_answer" required maxLength={1000} className="mt-1.5 h-10 w-full rounded-lg border border-[#d6ded7] bg-white px-3 outline-none focus:border-[#4e8767]" />
                    </label>
                    <label className="block text-sm font-medium text-[#38443b]">What is affected?
                      <input name="affected_answer" required maxLength={1000} className="mt-1.5 h-10 w-full rounded-lg border border-[#d6ded7] bg-white px-3 outline-none focus:border-[#4e8767]" />
                    </label>
                    <label className="block text-sm font-medium text-[#38443b]">Are you blocked?
                      <select name="blocked_answer" required className="mt-1.5 h-10 w-full rounded-lg border border-[#d6ded7] bg-white px-3 outline-none focus:border-[#4e8767]">
                        <option value="">Choose one</option><option value="yes">Yes</option><option value="partially">Partially</option><option value="no">No</option>
                      </select>
                    </label>
                    <label className="block text-sm font-medium text-[#38443b]">Is this a request for access or a permission change?
                      <select name="access_request_confirmed" required className="mt-1.5 h-10 w-full rounded-lg border border-[#d6ded7] bg-white px-3 outline-none focus:border-[#4e8767]">
                        <option value="">Choose one</option><option value="yes">Yes</option><option value="no">No</option><option value="not_sure">Not sure</option>
                      </select>
                    </label>
                  </div>
                )}
                <label className="block text-sm font-medium text-[#38443b]">Description
                  <textarea name="description" required minLength={5} maxLength={5000} rows={3} className="mt-1.5 w-full resize-y rounded-lg border border-[#d6ded7] bg-white px-3 py-2 outline-none focus:border-[#4e8767] focus:ring-2 focus:ring-[#4e8767]/15" placeholder="What happened, and when did it start?" />
                </label>
                <p className="text-xs leading-5 text-[#778078]">Do not include passwords or sensitive account details. This synthetic pilot does not notify a real support team or change access.</p>
                {ticketError && <p role="alert" className="text-sm text-[#a33f35]">{ticketError}</p>}
                {ticketMessage && <p role="status" className="text-sm font-medium text-[#34714f]">{ticketMessage}</p>}
                <button disabled={submitting} className="flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-[#174c3d] px-4 font-medium text-white transition hover:bg-[#103c30] disabled:opacity-60">
                  <Send size={16} />{submitting ? "Submitting..." : "Submit ticket"}
                </button>
              </form>

              <div className="mt-7 border-t border-[#edf0ec] pt-5">
                <div className="mb-3 flex items-center justify-between gap-2">
                  <h3 className="text-base font-semibold">Your tickets</h3>
                  <button type="button" title="Refresh ticket status" aria-label="Refresh ticket status" onClick={() => setRefreshKey((key) => key + 1)} className="grid size-8 place-items-center rounded-md text-[#526158] hover:bg-[#f3f5f2]"><RefreshCw size={16} /></button>
                </div>
                {ticketError && !tickets.length && <p className="text-sm text-[#a33f35]">{ticketError}</p>}
                {!tickets.length && <p className="rounded-lg bg-[#f3f5f2] px-3 py-4 text-sm text-[#778078]">No tickets yet. Submitted tickets will appear here.</p>}
                <ul className="space-y-3">
                  {tickets.map((ticket) => (
                    <li key={ticket.id} className="rounded-lg border border-[#dce3dc] p-3">
                      <div className="flex items-start justify-between gap-3">
                        <div><p className="text-xs text-[#778078]">Ticket #{ticket.id} · {ticket.category}</p><p className="mt-1 font-medium">{ticket.title}</p></div>
                        <span className="rounded-full bg-[#edf3ee] px-2 py-1 text-xs font-medium capitalize text-[#245640]">{ticket.status}</span>
                      </div>
                      <p className="mt-2 text-sm text-[#647168]">{ticket.status_message}</p>
                      {ticket.approval_status === "pending" && <p className="mt-1 text-xs font-medium text-[#8a5b1d]">A human approver must decide this request. No access is granted automatically.</p>}
                      {ticket.approval_status === "approved" && <p className="mt-1 text-xs text-[#526158]">Human approval recorded. Any required provisioning remains a separate support action.</p>}
                      {ticket.approval_status === "rejected" && <p className="mt-1 text-xs text-[#a33f35]">The human approver rejected this request.</p>}
                      {ticket.assigned_team && <p className="mt-1 text-xs text-[#778078]">Routed to {ticket.assigned_team}{ticket.confidence_band === "rule" ? " · rule-based route" : ticket.confidence !== null ? ` · synthetic model confidence ${(ticket.confidence * 100).toFixed(0)}%` : ""}</p>}
                    </li>
                  ))}
                </ul>
                <p className="mt-3 text-xs leading-5 text-[#818a83]">Status refreshes automatically every 15 seconds. Any model confidence shown is a shadow-mode estimate on synthetic data, not measured accuracy.</p>
              </div>
            </div>
          ) : session ? (
            <StaffWorkspace session={session} onSignOut={() => { setSession(null); setTickets([]); }} />
          ) : (
            <>
              <div className="mb-7">
                <div className="mb-4 grid size-10 place-items-center rounded-lg bg-[#edf3ee] text-[#397154]"><LockKeyhole size={19} /></div>
                <h2 className="text-2xl font-semibold tracking-tight">Sign in to continue</h2>
                <p className="mt-1 text-sm text-[#778078]">Use a seeded pilot account.</p>
              </div>
              <form className="space-y-4" onSubmit={handleLogin}>
                <label className="block text-sm font-medium text-[#38443b]">Username
                  <input name="username" required autoComplete="username" className="mt-1.5 h-11 w-full rounded-lg border border-[#d6ded7] bg-white px-3 outline-none transition focus:border-[#4e8767] focus:ring-2 focus:ring-[#4e8767]/15" />
                </label>
                <label className="block text-sm font-medium text-[#38443b]">Password
                  <input name="password" type="password" required autoComplete="current-password" className="mt-1.5 h-11 w-full rounded-lg border border-[#d6ded7] bg-white px-3 outline-none transition focus:border-[#4e8767] focus:ring-2 focus:ring-[#4e8767]/15" />
                </label>
                {error && <p role="alert" className="text-sm text-[#a33f35]">{error}</p>}
                <button disabled={busy} className="flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-[#174c3d] px-4 font-medium text-white transition hover:bg-[#103c30] disabled:opacity-60">
                  {busy ? "Signing in..." : "Sign in"}<ArrowUpRight size={17} />
                </button>
              </form>
              <p className="mt-5 border-t border-[#edf0ec] pt-4 text-xs leading-5 text-[#818a83]">Access is role-based. Privileged actions are reserved for human approvers.</p>
            </>
          )}
        </section>
      </section>
      <footer className="mx-auto flex max-w-7xl items-center justify-between border-t border-[#dce3dc] px-6 py-5 text-xs text-[#818a83] lg:px-10">
        <span>Support Desk Pilot</span><span>Shadow-mode estimate on synthetic data</span>
      </footer>
    </main>
  );
}