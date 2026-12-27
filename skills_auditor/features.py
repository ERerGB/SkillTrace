"""Local-only product capability flags, independent of consent and authorization.

Stable keys and a typed default/value/reason boundary allow a future flag
provider without adding a runtime service or changing existing user settings.
"""
from dataclasses import dataclass
import os
from typing import Mapping, Optional


@dataclass(frozen=True)
class Feature:
    key: str
    environment: str
    default: bool
    scope: str


HOSTED_CATALOG = Feature("hosted-catalog", "SKILLTRACE_HOSTED_CATALOG", False,
                         "Remote catalog enrollment, discovery and transactions")
HANDBOOK_PILOT = Feature("handbook-pilot", "SKILLTRACE_HANDBOOK_PILOT", False,
                        "New experimental trial admission and automatic observation")
LEGACY_WRITES = Feature("legacy-route-dedup-writes", "SKILLTRACE_LEGACY_ROUTE_DEDUP_WRITES", True,
                       "Legacy route/dedup filesystem mutations; compatible default during review")
SKILL_TRACE_PLUGIN = Feature("skill-trace-plugin", "SKILLTRACE_PLUGIN", True,
                            "Plugin capture capability; user consent is separately required")

FEEDBACK_SUBMIT = Feature("feedback-submit", "SKILLTRACE_FEEDBACK_SUBMIT", False,
                          "Network submission of a locally reviewed support report")

FEATURES = (HOSTED_CATALOG, HANDBOOK_PILOT, LEGACY_WRITES, SKILL_TRACE_PLUGIN, FEEDBACK_SUBMIT)


@dataclass(frozen=True)
class Decision:
    feature: Feature
    enabled: bool
    reason: str

    def as_dict(self):
        return {"key": self.feature.key, "environment": self.feature.environment,
                "default": self.feature.default, "enabled": self.enabled,
                "reason": self.reason, "scope": self.feature.scope}


def evaluate(feature: Feature, environment: Optional[Mapping[str, str]] = None) -> Decision:
    """Read the local provider on every call; invalid values fail closed."""
    env = os.environ if environment is None else environment
    raw = env.get(feature.environment)
    if raw is None:
        return Decision(feature, feature.default, "default")
    if raw in ("0", "1"):
        return Decision(feature, raw == "1", "environment")
    # Avoid echoing arbitrary values. Missing and malformed are distinct.
    return Decision(feature, False, "invalid")


def enabled(feature: Feature) -> bool:
    return evaluate(feature).enabled


class FeatureDisabledError(ValueError):
    code = "feature_disabled"
    exit_code = 3

    def __init__(self, feature: Feature):
        super().__init__(f"Product feature {feature.key} is disabled ({feature.environment}). "
                         "Existing records and installations are retained.")
        self.feature = feature


def require_enabled(feature: Feature):
    if not enabled(feature):
        raise FeatureDisabledError(feature)


def status():
    return {"schema_version": 1, "provider": "local-environment",
            "features": [evaluate(feature).as_dict() for feature in FEATURES]}
