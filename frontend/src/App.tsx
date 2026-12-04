import { useState } from "react";
import { ArrowUpRight, CircleCheck, LifeBuoy, LockKeyhole } from "lucide-react";
import CalculatorPage from "./CalculatorPage";
import EmployeePortal from "./EmployeePortal";
import StaffWorkspace from "./StaffWorkspace";

type Session = {
  access_token: string;
  user: { display_name: string; role: string; team?: string | null; experiment_arm?: string | null };
};

export default function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [showCalculator, setShowCalculator] = useState(false);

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
            <EmployeePortal session={session} onSignOut={() => setSession(null)} />
          ) : session ? (
            <StaffWorkspace session={session} onSignOut={() => setSession(null)} />
          ) : showCalculator ? (
            <CalculatorPage onBack={() => setShowCalculator(false)} />
          ) : (
            <>
              <div className="mb-7">
                <div className="mb-4 grid size-10 place-items-center rounded-lg bg-[#edf3ee] text-[#397154]"><LockKeyhole size={19} /></div>
                <h2 className="text-2xl font-semibold tracking-tight">Sign in to continue</h2>
                <p className="mt-1 text-sm text-[#778078]">Use a seeded pilot account.</p>
                <button type="button" onClick={() => setShowCalculator(true)} className="mt-4 h-9 rounded-lg border border-[#d6ded7] px-3 text-sm font-medium text-[#38443b]">Open impact calculator</button>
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
