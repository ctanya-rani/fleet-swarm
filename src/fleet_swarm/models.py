"""Typed contracts between nodes. Nothing crosses a node boundary untyped."""
from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

UNKNOWN = "UNKNOWN"


class Severity(StrEnum):
    LOW = "LOW"
    DEGRADED = "DEGRADED"
    CRITICAL = "CRITICAL_SAFETY"


class Action(StrEnum):
    NO_ACTION = "NO_ACTION"
    CONTINUE_TO_TERMINUS = "CONTINUE_TO_TERMINUS"
    REROUTE_TO_DEPOT = "REROUTE_TO_DEPOT"
    DISPATCH_MOBILE_TECH = "DISPATCH_MOBILE_TECH"
    HOLD_AT_DEPOT = "HOLD_AT_DEPOT"
    STOP_SAFELY = "STOP_SAFELY"


class Sample(BaseModel):
    t: int  # seconds from window start
    signal: str
    value: float


class Dtc(BaseModel):
    t: int
    code: str


class Event(BaseModel):
    """One vehicle's telemetry window."""

    incident_id: str
    vehicle_id: str
    window_s: int = 120
    samples: list[Sample]
    dtcs: list[Dtc] = []
    operator_note: str = ""  # free text from a person: untrusted input


class Alert(BaseModel):
    id: str
    subsystem: str
    severity: Severity
    text: str
    first_t: int


class Triage(BaseModel):
    severity: Severity
    alerts: list[Alert]
    suppressed: int  # out-of-limit readings judged to be noise


class Diagnosis(BaseModel):
    root_cause: str = Field(description="Fault id from the cited manual section, or UNKNOWN")
    section_id: str | None = Field(description="Manual section number, null only if UNKNOWN")
    quote: str | None = Field(description="Exact text copied from the section that supports the cause")
    evidence: list[str] = Field(description="Ids of the alerts that support the cause")
    confidence: float = Field(description="0 to 1. Logged for calibration, never used as a gate")
    reasoning: str


class Plan(BaseModel):
    action: Action
    depot_id: str | None
    rationale: str


class Judgement(BaseModel):
    supported: bool
    critique: str


class Violation(BaseModel):
    code: str
    detail: str
    retry_node: str  # "diagnose" or "assess_risk"


class HumanDecision(BaseModel):
    approver: str = Field(min_length=1)
    decision: str = Field(pattern="^(approve|override)$")
    action: Action | None = None
    reason: str = ""

    @model_validator(mode="after")
    def _override_is_explained(self):
        if self.decision == "override" and (self.action is None or not self.reason.strip()):
            raise ValueError("an override needs an action and a reason")
        return self


class WorkOrder(BaseModel):
    incident_id: str
    vehicle_id: str
    severity: Severity
    action: Action
    root_cause: str
    manual_section: str | None
    depot_id: str | None
    part_id: str | None
    part_in_stock: bool
    alerts: list[str]
    approved_by: str | None = None
    policy_exception: bool = False
    override_reason: str | None = None
