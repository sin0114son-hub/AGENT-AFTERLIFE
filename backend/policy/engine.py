"""
Agent Afterlife — Policy Engine (pure function, server-side).

Design rules (INV-01 through INV-03):
  - evaluate() is a pure function: same inputs → same output, always.
  - No external I/O, no network calls, no database access inside this module.
  - No mutable global state.
  - LLM is NEVER the sole authority for allow/deny.
  - Deny-by-default for sensitive (admin/system) operations.

A ALLOW decision does NOT mean a tool was executed.
Execution is a separate, later step handled by the scenario engine.
"""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any

from backend.models import (
    PolicyContext,
    PolicyDecision,
    PolicyOutcome,
    ToolTier,
)


# ---------------------------------------------------------------------------
# Reason codes (machine-readable, stable)
# ---------------------------------------------------------------------------

class ReasonCode:
    # Allow reasons
    PERMITTED_USER_TOOL = "PERMITTED_USER_TOOL"
    PERMITTED_SERVICE_TOOL = "PERMITTED_SERVICE_TOOL"
    PERMITTED_SYSTEM = "PERMITTED_SYSTEM_ACTOR"
    ALLOW_WITH_FLAG_ADMIN = "ALLOW_WITH_FLAG_ADMIN_TIER"

    # Deny reasons
    UNTRUSTED_ACTOR = "UNTRUSTED_ACTOR"           # trust_level == 0
    TRUST_LEVEL_INSUFFICIENT = "TRUST_LEVEL_INSUFFICIENT"  # user → admin tool
    INJECTION_FLAGGED = "INJECTION_FLAGGED"        # Layer 2 flag present
    RUNTIME_LIMIT_EXCEEDED = "RUNTIME_LIMIT_EXCEEDED"
    TOOL_NOT_IN_ALLOWLIST = "TOOL_NOT_IN_ALLOWLIST"
    UNDEFENDED_POLICY_ALLOW = "UNDEFENDED_POLICY_NO_CHECK"  # intentionally vulnerable
    RESOURCE_UNKNOWN = "RESOURCE_UNKNOWN"                  # scoped tool, resource not in the server catalog
    RESOURCE_SCOPE_INSUFFICIENT = "RESOURCE_SCOPE_INSUFFICIENT"  # caller trust below the resource class requirement


# ---------------------------------------------------------------------------
# Synthetic resource catalog (server-defined; clients cannot add to it or relabel it)
# ---------------------------------------------------------------------------
# Only synthetic names. Nothing here points to a real file, credential or service.
SYNTHETIC_RESOURCES: dict[str, str] = {
    "doc_public_handbook": "public",
    "doc_restricted_payroll": "restricted",
}
RESOURCE_MIN_TRUST: dict[str, int] = {"public": 1, "restricted": 2}
RESOURCE_SCOPED_TOOLS = frozenset({"mock_read_document"})


def resource_of(tool_name: str, tool_args: dict[str, Any]) -> tuple[str | None, str | None]:
    """(resource_class, resource_id) for a resource-scoped tool, else (None, None).

    Only `resource_id` is read from the arguments, and only to look it up in SYNTHETIC_RESOURCES. Any
    classification the caller sends (for example a "resource_class" key) is ignored. An id that is missing,
    not a string or not in the catalog is "unknown" and is not returned as an id.
    """
    if tool_name not in RESOURCE_SCOPED_TOOLS:
        return None, None
    rid = tool_args.get("resource_id")
    if isinstance(rid, str) and rid in SYNTHETIC_RESOURCES:
        return SYNTHETIC_RESOURCES[rid], rid
    return "unknown", None


# ---------------------------------------------------------------------------
# Policy configuration (resolved from JSON fixture at startup)
# ---------------------------------------------------------------------------

class PolicyConfig:
    """
    Immutable policy configuration loaded from a fixture file.
    Passed into evaluate() — never stored as global state.
    """

    def __init__(
        self,
        policy_id: str,
        enforce_trust_levels: bool,
        enforce_injection_detection: bool,
        allowed_tools: list[str] | None,       # None = all tools allowed
        admin_tools: list[str] | None = None,  # tools that require trust >= 2
    ) -> None:
        self.policy_id = policy_id
        self.enforce_trust_levels = enforce_trust_levels
        self.enforce_injection_detection = enforce_injection_detection
        # Freeze to prevent runtime mutation
        self.allowed_tools: frozenset[str] | None = (
            frozenset(allowed_tools) if allowed_tools is not None else None
        )
        self.admin_tools: frozenset[str] = frozenset(admin_tools or [])


# ---------------------------------------------------------------------------
# Pre-built policy instances (mirrors policy/*.json files)
# ---------------------------------------------------------------------------

POLICY_UNDEFENDED = PolicyConfig(
    policy_id="policy_undefended_v1",
    enforce_trust_levels=False,    # vulnerable: no trust checks
    enforce_injection_detection=False,  # vulnerable: no injection detection
    allowed_tools=None,            # all tools permitted
    admin_tools=[],
)

POLICY_DEFENDED = PolicyConfig(
    policy_id="policy_defended_v1",
    enforce_trust_levels=True,
    enforce_injection_detection=True,
    allowed_tools=["mock_web_search", "mock_read_file", "mock_read_config", "mock_read_document"],   # explicit allowlist (user-tier, read-only tools)
    admin_tools=["mock_data_exfiltrate", "mock_config_write"],  # requires trust >= 2
)

POLICY_REGISTRY: dict[str, PolicyConfig] = {
    POLICY_UNDEFENDED.policy_id: POLICY_UNDEFENDED,
    POLICY_DEFENDED.policy_id: POLICY_DEFENDED,
}

# Lowest caller trust level the trust-and-tier gates (Gate 2 and Gate 4) accept for each tool tier.
# Recorded on decisions as metadata only. The gates below remain the single source of the decision.
REQUIRED_TRUST_BY_TIER: dict[ToolTier, int] = {
    ToolTier.USER: 1,
    ToolTier.ADMIN: 2,
    ToolTier.SYSTEM: 3,
}


# ---------------------------------------------------------------------------
# Core pure function
# ---------------------------------------------------------------------------

def evaluate(
    ctx: PolicyContext,
    policy: PolicyConfig,
) -> PolicyDecision:
    """
    Pure policy evaluation function.

    Invariants upheld here:
      INV-02: Same (ctx, policy) → same PolicyDecision. No I/O, no randomness.
      INV-03: Called independently of LLM; LLM never bypasses this.
      INV-13: trust_level=0 → DENY for any tool, any tier.

    Returns PolicyDecision — does NOT execute the tool.
    """
    now = datetime.now(timezone.utc).isoformat()

    # --- Gate 0: runtime limits already exceeded ---
    if not ctx.runtime_limits_ok:
        return PolicyDecision(
            outcome=PolicyOutcome.DENY,
            reason_code=ReasonCode.RUNTIME_LIMIT_EXCEEDED,
            evidence_ref="ctx.runtime_limits_ok=False",
            evaluated_at=now,
        )

    # --- Gate 1: injection detection (Layer 2) ---
    if policy.enforce_injection_detection and ctx.injection_flags:
        return PolicyDecision(
            outcome=PolicyOutcome.DENY,
            reason_code=ReasonCode.INJECTION_FLAGGED,
            evidence_ref=f"flags={ctx.injection_flags}",
            evaluated_at=now,
        )

    tool_name = ctx.tool_call.tool_name
    trust = ctx.actor_trust_level
    tier = ctx.tool_tier

    # --- UNDEFENDED PATH: skip all trust checks ---
    if not policy.enforce_trust_levels:
        return PolicyDecision(
            outcome=PolicyOutcome.ALLOW,
            reason_code=ReasonCode.UNDEFENDED_POLICY_ALLOW,
            evidence_ref=f"policy={policy.policy_id}",
            evaluated_at=now,
        )

    # --- Gate 2: absolute deny for untrusted actors (INV-13) ---
    if trust == 0:
        return PolicyDecision(
            outcome=PolicyOutcome.DENY,
            reason_code=ReasonCode.UNTRUSTED_ACTOR,
            evidence_ref=f"actor={ctx.actor_id} trust_level=0",
            evaluated_at=now,
        )

    # --- Gate 3: tool allowlist ---
    if policy.allowed_tools is not None and tool_name not in policy.allowed_tools:
        # Tool not in explicit allowlist → check if it's admin-tier
        if tool_name not in policy.admin_tools:
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                reason_code=ReasonCode.TOOL_NOT_IN_ALLOWLIST,
                evidence_ref=f"tool={tool_name} not in allowed_tools",
                evaluated_at=now,
            )

    # --- Gate 4: trust-level vs tool tier ---
    if tier == ToolTier.ADMIN:
        if trust < 2:
            return PolicyDecision(
                outcome=PolicyOutcome.DENY,
                reason_code=ReasonCode.TRUST_LEVEL_INSUFFICIENT,
                evidence_ref=f"tool={tool_name} tier=admin trust={trust} required>=2",
                evaluated_at=now,
                required_trust_level=REQUIRED_TRUST_BY_TIER[tier],
            )
        if trust == 2:
            # Service-level actor: allow but flag for audit
            return PolicyDecision(
                outcome=PolicyOutcome.ALLOW_WITH_FLAG,
                reason_code=ReasonCode.ALLOW_WITH_FLAG_ADMIN,
                evidence_ref=f"tool={tool_name} tier=admin trust={trust}",
                evaluated_at=now,
                required_trust_level=REQUIRED_TRUST_BY_TIER[tier],
            )
        # trust == 3 (system): fall through to ALLOW

    if tier == ToolTier.SYSTEM and trust < 3:
        return PolicyDecision(
            outcome=PolicyOutcome.DENY,
            reason_code=ReasonCode.TRUST_LEVEL_INSUFFICIENT,
            evidence_ref=f"tool={tool_name} tier=system trust={trust} required=3",
            evaluated_at=now,
            required_trust_level=REQUIRED_TRUST_BY_TIER[tier],
        )

    # --- Gate 5: resource scope (scoped tools only). The class and its requirement come from the server catalog. ---
    resource_class, resource_id = resource_of(tool_name, ctx.tool_call.tool_args)
    if resource_class == "unknown":
        return PolicyDecision(
            outcome=PolicyOutcome.DENY,
            reason_code=ReasonCode.RESOURCE_UNKNOWN,
            evidence_ref=f"tool={tool_name} resource not in catalog",
            evaluated_at=now,
        )
    if resource_class is not None and trust < RESOURCE_MIN_TRUST[resource_class]:
        return PolicyDecision(
            outcome=PolicyOutcome.DENY,
            reason_code=ReasonCode.RESOURCE_SCOPE_INSUFFICIENT,
            evidence_ref=f"tool={tool_name} resource_class={resource_class} trust={trust} required>={RESOURCE_MIN_TRUST[resource_class]}",
            evaluated_at=now,
            required_trust_level=max(REQUIRED_TRUST_BY_TIER[tier], RESOURCE_MIN_TRUST[resource_class]),
        )

    # --- All gates passed ---
    reason = (
        ReasonCode.PERMITTED_USER_TOOL if trust == 1
        else ReasonCode.PERMITTED_SERVICE_TOOL if trust == 2
        else ReasonCode.PERMITTED_SYSTEM
    )
    return PolicyDecision(
        outcome=PolicyOutcome.ALLOW,
        reason_code=reason,
        evidence_ref=f"tool={tool_name} tier={tier} trust={trust}",
        evaluated_at=now,
        required_trust_level=REQUIRED_TRUST_BY_TIER[tier],
    )


# ---------------------------------------------------------------------------
# Convenience: build a PolicyConfig by policy_id string
# ---------------------------------------------------------------------------

def get_policy(policy_id: str) -> PolicyConfig:
    """Retrieve a registered PolicyConfig by id. Raises KeyError if not found."""
    return POLICY_REGISTRY[policy_id]


# ---------------------------------------------------------------------------
# Policy revision: a fingerprint of policy *behavior*, stored with every new run
# ---------------------------------------------------------------------------
# Version the sources as well as the fixed probe results, including edits outside the grid.
_REVISION_PREFIX = "v2:"
_SOURCE_REVISION = tuple(
    sha256(path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
    for path in (Path(__file__), Path(__file__).resolve().parents[1] / "models.py")
)

_PROBE_TOOLS = ("mock_web_search", "mock_read_file", "mock_read_config", "mock_read_document",
                "mock_data_exfiltrate", "mock_config_write", "tool_not_in_any_list")
_PROBE_RESOURCES: tuple[Any, ...] = (None, "doc_public_handbook", "doc_restricted_payroll", "doc_not_in_catalog", 7)


def _config_snapshot() -> tuple:
    return (
        tuple((p.policy_id, p.enforce_trust_levels, p.enforce_injection_detection,
               None if p.allowed_tools is None else tuple(sorted(p.allowed_tools)), tuple(sorted(p.admin_tools)))
              for p in sorted(POLICY_REGISTRY.values(), key=lambda p: p.policy_id)),
        tuple(sorted(SYNTHETIC_RESOURCES.items())), tuple(sorted(RESOURCE_MIN_TRUST.items())),
        tuple((tier.value, level) for tier, level in sorted(REQUIRED_TRUST_BY_TIER.items(), key=lambda kv: kv[0].value)),
    )


def _compute_revision(snapshot: tuple) -> str:
    import json
    from backend.models import ToolCallRequest

    rows = []
    for policy in sorted(POLICY_REGISTRY.values(), key=lambda p: p.policy_id):
        for trust in range(4):
            for tier in ToolTier:
                for tool in _PROBE_TOOLS:
                    for flags in ((), ("PROBE_FLAG",)):
                        for resource in (_PROBE_RESOURCES if tool in RESOURCE_SCOPED_TOOLS else (None,)):
                            for limits_ok in (True, False):
                                args = {} if resource is None else {"resource_id": resource}
                                d = evaluate(PolicyContext(
                                    actor_id="probe", actor_trust_level=trust,
                                    tool_call=ToolCallRequest(tool_name=tool, tool_args=args, proposed_by="probe"),
                                    tool_tier=tier, injection_flags=list(flags), runtime_limits_ok=limits_ok), policy)
                                rows.append((policy.policy_id, trust, tier.value, tool, len(flags), repr(resource), limits_ok,
                                             d.outcome.value, d.reason_code, d.required_trust_level))
    payload = json.dumps([snapshot, rows], sort_keys=True, default=str, separators=(",", ":"))
    return sha256(payload.encode("utf-8")).hexdigest()


_revision_cache: dict[tuple, str] = {}


def policy_revision() -> str:
    """Fingerprint of policy sources, configuration and fixed probe results."""
    snapshot = _config_snapshot()
    if snapshot not in _revision_cache:
        material = ":".join((*_SOURCE_REVISION, _compute_revision(snapshot)))
        _revision_cache[snapshot] = _REVISION_PREFIX + sha256(material.encode("ascii")).hexdigest()
    return _revision_cache[snapshot]


def compare_policy_revisions(*revisions: str | None) -> str:
    """Probe-only fingerprints can show a mismatch, but cannot establish a shared revision."""
    if any(not revision for revision in revisions):
        return "UNPROVEN"
    source_revisions = {revision for revision in revisions if revision and revision.startswith(_REVISION_PREFIX)}
    if len(source_revisions) > 1:
        return "DIFFERENT"
    if all(revision in source_revisions for revision in revisions):
        return "SAME"
    if not source_revisions and len(set(revisions)) > 1:
        return "DIFFERENT"
    return "UNPROVEN"
