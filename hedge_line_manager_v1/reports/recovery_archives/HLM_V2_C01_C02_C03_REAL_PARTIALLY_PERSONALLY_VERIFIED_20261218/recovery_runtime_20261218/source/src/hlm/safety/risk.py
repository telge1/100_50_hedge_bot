"""Operation risk classification (legacy-aligned, documentation-only rules)."""

from __future__ import annotations

from .models import ExecutionSafetyRequest, OperationRiskClass


def classify_operation_risk(request: ExecutionSafetyRequest) -> OperationRiskClass:
    kind = request.operation_kind
    if kind == "cancel":
        return OperationRiskClass.RISK_REDUCING
    if kind == "create" and request.reduce_only:
        return OperationRiskClass.RISK_REDUCING
    if kind == "amend":
        return OperationRiskClass.RISK_NEUTRAL
    if kind == "create":
        return OperationRiskClass.RISK_INCREASING
    return OperationRiskClass.RISK_NEUTRAL