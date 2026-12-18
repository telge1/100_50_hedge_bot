"""Central execution safety and authorization (Phase 3a.3)."""

from .credential_factory import credential_for_safety_request
from .evaluate import evaluate_central_execution_safety, validate_credential_binding
from .models import (
    AuthorizationContext,
    CentralSafetyPolicy,
    CoordinatorAuthorizationSnapshot,
    ExecutionAuthorizationCredential,
    ExecutionSafetyRequest,
    ExecutionSessionBinding,
    OperationRiskClass,
)
from .outcomes import may_authorize_fresh_submission_after_outcome, resubmit_rejection_for_prior_outcome
from .rejection_codes import (
    AUTH_AMBIGUOUS_BLOCKS_RESUBMIT,
    AUTH_CREDENTIAL_BINDING_MISMATCH,
    AUTH_EXCHANGE_EVIDENCE_REQUIRED,
    AUTH_FOREIGN_ORDER_ID,
    AUTH_FOREIGN_ORDER_LINK,
    AUTH_OWNERSHIP_CHECK_REQUIRED,
    AUTH_SESSION_BINDING_REQUIRED,
    AUTH_SESSION_EVIDENCE_MISSING,
    AUTH_SETUP_MISMATCH,
    AUTH_SHORT_PRIMARY_BLOCKED,
    AUTH_STALE_AUTHORIZATION_SNAPSHOT,
    AUTH_STALE_TRADE_GENERATION,
    DUPLICATE_OPERATION_SUBMISSION,
)

__all__ = [
    "AUTH_AMBIGUOUS_BLOCKS_RESUBMIT",
    "AUTH_CREDENTIAL_BINDING_MISMATCH",
    "AUTH_EXCHANGE_EVIDENCE_REQUIRED",
    "AUTH_FOREIGN_ORDER_ID",
    "AUTH_FOREIGN_ORDER_LINK",
    "AUTH_OWNERSHIP_CHECK_REQUIRED",
    "AUTH_SESSION_BINDING_REQUIRED",
    "AUTH_SESSION_EVIDENCE_MISSING",
    "AUTH_SETUP_MISMATCH",
    "AUTH_SHORT_PRIMARY_BLOCKED",
    "AUTH_STALE_AUTHORIZATION_SNAPSHOT",
    "AUTH_STALE_TRADE_GENERATION",
    "AuthorizationContext",
    "CentralSafetyPolicy",
    "CoordinatorAuthorizationSnapshot",
    "ExecutionAuthorizationCredential",
    "ExecutionSafetyRequest",
    "ExecutionSessionBinding",
    "OperationRiskClass",
    "DUPLICATE_OPERATION_SUBMISSION",
    "credential_for_safety_request",
    "evaluate_central_execution_safety",
    "may_authorize_fresh_submission_after_outcome",
    "resubmit_rejection_for_prior_outcome",
    "validate_credential_binding",
]