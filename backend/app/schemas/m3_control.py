"""Response contracts of the M3 Control API (documentation and contract tests).

The endpoints return plain JSON built by ``app.services.m3_control``; these models
describe the stable fields every consumer (MCP tools, the future Claude Artifact)
can rely on. Extra fields may be added without breaking consumers.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

ValidationStatus = Literal["OK", "WARNING", "ERROR", "NOT_VERIFIED"]
SourceStatus = Literal["AVAILABLE", "PARTIAL", "UNAVAILABLE", "NOT_GENERATED"]


class M3Finding(BaseModel):
    model_config = ConfigDict(extra="allow")

    finding_id: str
    check_id: str
    category: str
    task_id: str | None
    source_id: str
    source_type: str
    task_title: str | None
    assigned_user: list[str]
    department: str | None
    validation_status: ValidationStatus
    reason: str | None
    comment: str | None
    missing_fields: list[str]
    source_url: str | None
    recommended_action: str | None
    details: dict[str, Any]


class M3Source(BaseModel):
    model_config = ConfigDict(extra="allow")

    source: str
    kind: Literal["live", "stored"]
    status: SourceStatus
    stored_at: str | None = None
    read_at: str | None = None
    stale: bool | None = None
    detail: str | None = None


class M3Dates(BaseModel):
    model_config = ConfigDict(extra="allow")

    report_date: str
    planning_date: str
    next_calendar_day: str
    next_working_day: str
    timezone: str
    generated_at: str


class M3Counts(BaseModel):
    total_checks: int
    passed_checks: int
    warnings: int
    errors: int
    unverified_checks: int


class M3ControlSummary(M3Dates, M3Counts):
    snapshot_id: str
    generation_timestamp: str
    rules_version: str
    verification_state: Literal["COMPLETE", "INCOMPLETE"]
    stale_data_warnings: list[dict[str, Any]]
    daily_validation: dict[str, Any]
    snapshot: dict[str, Any]
    tomorrow_planning: dict[str, Any]
    slot_conflicts: list[dict[str, Any]]
    workload_analysis: dict[str, Any]
    open_notes: dict[str, Any]
    meeting_reconciliation: dict[str, Any]
    findings: list[M3Finding]
    source_availability: dict[str, M3Source]
    untrusted_text_notice: str
