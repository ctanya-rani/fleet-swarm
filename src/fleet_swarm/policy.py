"""The safety envelope: which actions are allowed. Agents choose inside it, never around it."""
from __future__ import annotations

from .models import Action, Severity, Triage


def allowed_actions(triage: Triage, in_service: bool) -> list[Action]:
    """Allowed actions, safest default first."""
    if triage.severity == Severity.LOW:
        return [Action.NO_ACTION]
    if not in_service:
        return [Action.HOLD_AT_DEPOT]
    if triage.severity == Severity.CRITICAL:
        return [Action.STOP_SAFELY]
    if any(a.subsystem in ("brakes", "unknown") for a in triage.alerts):
        return [Action.DISPATCH_MOBILE_TECH]
    return [Action.REROUTE_TO_DEPOT, Action.DISPATCH_MOBILE_TECH, Action.CONTINUE_TO_TERMINUS]
