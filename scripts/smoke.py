"""Exercise a freshly seeded Support Desk API across roles and experiment arms."""

import argparse
import hashlib
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class Api:
    """Small standard-library JSON client for the smoke workflow."""

    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")

    def request(self, method: str, path: str, token: str | None = None, payload: dict | None = None):
        headers = {"Accept": "application/json"}
        body = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload).encode("utf-8")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = Request(f"{self.base_url}{path}", data=body, headers=headers, method=method)
        try:
            with urlopen(request, timeout=60) as response:
                content = response.read()
        except HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"{method} {path} returned HTTP {error.code}: {detail}") from error
        except URLError as error:
            raise RuntimeError(f"Could not reach API at {self.base_url}: {error.reason}") from error
        return json.loads(content) if content else None


def expected_arm(employee_id: str) -> str:
    bucket = int(hashlib.sha256(employee_id.encode()).hexdigest()[:8], 16) % 100
    return "treatment" if bucket < 80 else "control"


def seeded_employee(arm: str) -> str:
    for index in range(1, 10000):
        if expected_arm(f"SYN-EMP-{index:04d}") == arm:
            return f"employee_{index:04d}"
    raise RuntimeError(f"No seeded employee found for the {arm} arm")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default=os.environ.get("SUPPORT_DESK_API_BASE", "http://127.0.0.1:8000"),
        help="API origin (default: SUPPORT_DESK_API_BASE or http://127.0.0.1:8000)",
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("SUPPORT_DESK_DEMO_PASSWORD"),
        help="Seeded demo password (default: SUPPORT_DESK_DEMO_PASSWORD)",
    )
    args = parser.parse_args()
    if not args.password:
        parser.error("provide --password or set SUPPORT_DESK_DEMO_PASSWORD")

    api = Api(args.base_url)
    health = api.request("GET", "/health")
    require(health == {"status": "ok", "data": "synthetic", "seeded": True}, f"Unexpected health response: {health}")
    print("OK health and seeded baseline")

    def login(username: str, role: str | None = None) -> str:
        response = api.request("POST", "/auth/login", payload={"username": username, "password": args.password})
        require(role is None or response["user"]["role"] == role, f"{username} did not authenticate as {role}")
        return response["access_token"]

    triage_token = login("demo_triage_agent", "triage_agent")
    require(isinstance(api.request("GET", "/staff/triage/queue", triage_token), list), "Triage queue was not a list")
    print("OK triage role")

    tickets = []
    resolver_tokens: dict[str, str] = {}
    for arm in ("treatment", "control"):
        employee_username = seeded_employee(arm)
        employee_token = login(employee_username, "employee")
        profile = api.request("GET", "/auth/me", employee_token)
        require(profile["experiment_arm"] == arm, f"{employee_username} was assigned to the wrong experiment arm")
        intake = api.request("POST", "/intake/start", employee_token)
        require(intake["experiment_arm"] == arm, f"Intake reported the wrong arm for {employee_username}")

        payload = {
            "category": "VPN access",
            "title": f"Smoke test {arm} access request",
            "description": "Request access to the VPN for the smoke test.",
            "intake_event_id": intake["event_id"],
        }
        if arm == "treatment":
            payload.update(
                {
                    "need_answer": "Please grant VPN access for the smoke test.",
                    "affected_answer": "The smoke test cannot proceed without access.",
                    "blocked_answer": "yes",
                    "access_request_confirmed": "yes",
                }
            )
        ticket = api.request("POST", "/tickets", employee_token, payload)
        require(ticket["experiment_arm"] == arm, f"Created ticket did not retain the {arm} arm")
        require(
            any(item["id"] == ticket["id"] for item in api.request("GET", "/tickets", employee_token)),
            f"{employee_username} cannot see its new ticket",
        )

        if ticket["status"] == "triage":
            api.request("POST", f"/staff/triage/tickets/{ticket['id']}/first-touch", triage_token)
            ticket = api.request(
                "POST",
                f"/staff/triage/tickets/{ticket['id']}/route",
                triage_token,
                {"team": "Network Access"},
            )
        team = ticket["assigned_team"]
        require(bool(team), f"Ticket {ticket['id']} has no assigned team after triage")
        resolver_username = f"resolver_{team.lower().replace(' ', '_')}"
        if resolver_username not in resolver_tokens:
            resolver_tokens[resolver_username] = login(resolver_username, "resolver")
        resolver_token = resolver_tokens[resolver_username]
        require(
            isinstance(api.request("GET", "/staff/resolver/queue", resolver_token), list),
            "Resolver queue was not a list",
        )
        api.request("POST", f"/staff/resolver/tickets/{ticket['id']}/start", resolver_token)

        if arm == "control":
            approval = api.request(
                "POST",
                f"/staff/resolver/tickets/{ticket['id']}/request-approval",
                resolver_token,
            )
        else:
            approvals = api.request("GET", "/approvals", login("demo_approver", "approver"))
            approval = next((item for item in approvals if item["ticket_id"] == ticket["id"]), None)
            require(approval is not None, "Treatment ticket did not create its approval request")

        approver_token = login("demo_approver", "approver")
        decision = api.request(
            "POST",
            f"/approvals/{approval['id']}/decision",
            approver_token,
            {"decision": "approve", "note": "Smoke-test human approval only; no access was provisioned."},
        )
        require(decision["status"] == "approved", f"Approval for ticket {ticket['id']} was not recorded")
        api.request(
            "POST",
            f"/staff/resolver/tickets/{ticket['id']}/close",
            resolver_token,
            {"resolution_code": "fixed", "note": "Smoke-test workflow completed."},
        )
        feedback = api.request(
            "POST",
            f"/tickets/{ticket['id']}/csat",
            employee_token,
            {"score": 5},
        )
        require(feedback["csat_score"] == 5, f"CSAT was not saved for ticket {ticket['id']}")
        reopened = api.request("POST", f"/tickets/{ticket['id']}/reopen", employee_token)
        require(reopened["status"] == "assigned", f"Ticket {ticket['id']} did not reopen")
        tickets.append(ticket["id"])
        print(f"OK {arm} employee intake, approval, resolver close, CSAT, and reopen (ticket {ticket['id']})")

    approver_token = login("demo_approver", "approver")
    require(isinstance(api.request("GET", "/approvals", approver_token), list), "Approval queue was not a list")
    analyst_token = login("demo_analyst", "analyst")
    api.request("GET", "/analytics/summary", analyst_token)
    api.request("GET", "/analytics/shadow-report", analyst_token)
    print("OK approver and analyst roles")

    admin_token = login("demo_admin", "admin")
    require(api.request("GET", "/admin/ping", admin_token)["status"] == "admin access granted", "Admin check failed")
    api.request("GET", "/admin/thresholds", admin_token)
    api.request("GET", "/admin/stuck-thresholds", admin_token)
    api.request("GET", "/admin/audit", admin_token)
    api.request("GET", "/calculator")
    print(f"OK admin and calculator; smoke-tested tickets {tickets}")


if __name__ == "__main__":
    main()
