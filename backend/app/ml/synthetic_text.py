"""Deterministic, deliberately noisy employee support request text generator."""

import random

TEAMS = (
    "Network Access",
    "Identity and Access",
    "Endpoint Support",
    "Software Packaging",
    "Security Operations",
    "HR Systems",
    "Finance Apps",
)

TEAM_TEMPLATES: dict[str, tuple[str, ...]] = {
    "Network Access": (
        "The VPN disconnects whenever I open an internal site.",
        "I cannot connect to the company VPN from home.",
        "The virtual private network says authentication failed.",
        "Internal pages time out after the VPN says connected.",
        "My network tunnel drops every few minutes.",
        "The office wireless network will not accept my laptop.",
        "I can reach public sites but not the internal network.",
        "VPN login loops back to the sign-in screen.",
        "The secure connection is much slower than usual.",
        "A network certificate warning blocks my VPN connection.",
        "I lose access to shared drives when the tunnel reconnects.",
        "The company network is unavailable from this location.",
    ),
    "Identity and Access": (
        "My account is locked after several sign-in attempts.",
        "Single sign-on keeps returning me to the login page.",
        "The authenticator code is rejected for my work account.",
        "I cannot reset the password for the company portal.",
        "My account profile has the wrong sign-in details.",
        "The identity verification page will not load.",
        "I lost access to the second-factor prompt on my phone.",
        "A colleague cannot sign in to the shared work account.",
        "The directory lists my account as disabled.",
        "I get an access denied message after single sign-on.",
        "The password reset link says it has expired.",
        "My account is not recognized by the authentication service.",
    ),
    "Endpoint Support": (
        "My laptop freezes when I join a video call.",
        "The replacement computer will not start after the update.",
        "The built-in camera is missing from meeting settings.",
        "My keyboard stopped responding on the work laptop.",
        "The device battery drains quickly while it is asleep.",
        "The laptop screen flickers after waking from sleep.",
        "I cannot connect the approved docking station.",
        "The computer runs slowly when several apps are open.",
        "The microphone is not detected by the work computer.",
        "A system update left my laptop stuck on a restart screen.",
        "The company tablet will not sync its work profile.",
        "My headset is not recognized by the desktop device.",
    ),
    "Software Packaging": (
        "The approved design application is missing from my laptop.",
        "I need the current version of the reporting software installed.",
        "The company app catalog says this package is unavailable.",
        "A software update failed before the installation completed.",
        "The licensed editor asks me to install an older release.",
        "I cannot find the approved data-analysis package.",
        "The application installer closes without showing an error.",
        "My packaged desktop app is stuck on the previous version.",
        "The requested browser extension is not in the app catalog.",
        "The approved client software is missing after device setup.",
        "The package deployment failed on my work computer.",
        "I need help updating an application from the company catalog.",
    ),
    "Security Operations": (
        "A suspicious sign-in alert appeared for my work account.",
        "The security client quarantined a file I need for work.",
        "I received a message that looks like a phishing attempt.",
        "The endpoint protection warning keeps returning.",
        "A security scan reports a possible malware detection.",
        "The browser blocked a link from an unexpected email.",
        "I see an unfamiliar login notification in the security app.",
        "The device compliance check says there is a security issue.",
        "A file attachment was flagged by the mail security filter.",
        "The security dashboard reports repeated failed sign-ins.",
        "I may have opened a suspicious link on the work laptop.",
        "An endpoint alert appeared after I downloaded a document.",
    ),
    "HR Systems": (
        "The leave balance in the employee portal looks incorrect.",
        "I cannot submit my benefits selection in the HR system.",
        "The timesheet page does not save my hours.",
        "My manager cannot see the leave request in the HR portal.",
        "The employee profile page shows an outdated department.",
        "The payroll statement is missing from the people portal.",
        "I cannot update my emergency contact in the HR system.",
        "The benefits enrollment page returns an error.",
        "The annual review form will not open in the employee portal.",
        "My leave request status is not updating in the HR app.",
        "The onboarding checklist is stuck on an incomplete item.",
        "The employee self-service portal is unavailable for me.",
    ),
    "Finance Apps": (
        "The expense report export fails in the finance application.",
        "I cannot submit a travel claim in the expense tool.",
        "The invoice dashboard shows a blank page after sign-in.",
        "A finance report totals the entries incorrectly.",
        "The purchasing application rejects a valid cost center.",
        "The reimbursement form will not save the receipt.",
        "I cannot download the monthly ledger report.",
        "The finance app marks my submitted expense as a draft.",
        "The invoice approval screen does not show the latest status.",
        "The budgeting tool returns an error on the forecast page.",
        "A payment reconciliation report is missing several entries.",
        "The company card transaction is not visible in the finance app.",
        "The travel claim was rejected in the expense application.",
        "My travel claim was rejected by the expense tool.",
        "I cannot tell why the travel claim was rejected.",
        "The expense system rejected the submitted travel claim.",
    ),
}

TEAM_HINTS: dict[str, tuple[str, ...]] = {
    "Network Access": ("connection", "network", "VPN"),
    "Identity and Access": ("account", "sign-in", "password"),
    "Endpoint Support": ("laptop", "computer", "device"),
    "Software Packaging": ("application", "software", "install"),
    "Security Operations": ("security", "alert", "message"),
    "HR Systems": ("portal", "employee", "leave"),
    "Finance Apps": ("report", "expense", "invoice"),
}

VAGUE_PHRASES = (
    "Something is not working the way I expected.",
    "Could someone help me figure out where this request belongs?",
    "I tried again but got the same result.",
    "This started recently and I am not sure what changed.",
    "A work task is blocked and I cannot tell which tool is involved.",
    "I may have selected the wrong category for this issue.",
    "The page behaved strangely and then stopped responding.",
    "A colleague mentioned a similar problem but had no details.",
    "I need help with a request that is difficult to describe.",
    "The result does not match what I expected to happen.",
    "I have checked the usual steps and still need help.",
    "Several things seem related and I cannot isolate the cause.",
)

MIXED_TOPICS = (
    "I also noticed the employee portal is slow today.",
    "A colleague asked whether the new laptop setup is related.",
    "The issue began around the same time as a software update.",
)

OTHER_TEAM_WEIGHTS = (0.20, 0.18, 0.18, 0.16, 0.10, 0.10, 0.08)
VPN_TEAM_WEIGHTS = (0.68, 0.12, 0.06, 0.03, 0.04, 0.03, 0.04)


def generate_synthetic_request(
    randomizer: random.Random,
    category: str | None = None,
    true_team: str | None = None,
) -> tuple[str, str, str, str, str, str]:
    """Return category, true team, title, need, affected, and noisy description."""

    category = category or ("VPN access" if randomizer.random() < 0.46 else "Other / unclear")
    weights = VPN_TEAM_WEIGHTS if category == "VPN access" else OTHER_TEAM_WEIGHTS
    team = true_team or randomizer.choices(TEAMS, weights=weights, k=1)[0]
    if category not in {"Other / unclear", "VPN access"} or team not in TEAMS:
        raise ValueError("Synthetic examples require a supported category and resolver team")
    clean = randomizer.random() < 0.35
    if clean:
        need = randomizer.choice(TEAM_TEMPLATES[team])
        title = need.rstrip(".")
        description = f"Please help: {need}"
        affected = randomizer.choice(("Only my account", "Several teammates", "A work application", "I am not sure yet"))
        return category, team, title, need, affected, description
    vague = randomizer.random() < 0.385
    if vague:
        need = randomizer.choice(VAGUE_PHRASES)
        title = randomizer.choice(("Help needed with a work issue", "Request for support", "Unexpected problem"))
        other_teams = [candidate for candidate in TEAMS if candidate != team]
        other_team = randomizer.choice(other_teams)
        description = f"{randomizer.choice(VAGUE_PHRASES)} {randomizer.choice(TEAM_TEMPLATES[other_team])}"
        affected = randomizer.choice(("Only my account", "Several teammates", "A work application", "I am not sure yet"))
        return category, team, title, need, affected, description

    if randomizer.random() < 0.75:
        need = randomizer.choice(TEAM_HINTS[team])
        title = randomizer.choice(("Help needed with a work issue", "Request for support", "Unexpected problem"))
        signal = randomizer.choice(TEAM_TEMPLATES[team])
        description = f"{randomizer.choice(('I noticed this today:', 'Could someone check this?', 'One detail may help:'))} {signal}"
    else:
        need = randomizer.choice(TEAM_HINTS[team])
        title = randomizer.choice(("Help needed with a work issue", "Request for support", "Unexpected problem"))
        other_teams = [candidate for candidate in TEAMS if candidate != team]
        other_team = randomizer.choice(other_teams)
        description = f"I may need help with this. {randomizer.choice(TEAM_TEMPLATES[other_team])}"
    affected = randomizer.choice(("Only my account", "Several teammates", "A work application", "I am not sure yet"))
    if randomizer.random() < 0.12:
        description = description.replace("application", "applicaton", 1)
    if randomizer.random() < 0.18:
        mixed_topic = (
            "A separate travel claim was rejected while I was using the laptop."
            if team == "Endpoint Support"
            else randomizer.choice(MIXED_TOPICS)
        )
        description = f"{description} {mixed_topic}"
    return category, team, title, need, affected, description


def generate_labeled_examples(count: int, seed: int = 20261204) -> list[tuple[str, str, str, str, str, str]]:
    """Generate reproducible labeled examples as category/team/intake fields."""

    randomizer = random.Random(seed)
    return [generate_synthetic_request(randomizer) for _ in range(count)]