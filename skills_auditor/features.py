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
    implemented: bool = True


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

FOCUSED_UPGRADE_ADMISSION = Feature("focused-upgrade-admission", "SKILLTRACE_FOCUSED_UPGRADE_ADMISSION", True,
                                    "Admit new focused workspace update plans; existing reviewed records and recovery remain")
MODEL_PROFILE_ADMISSION = Feature("model-profile-admission", "SKILLTRACE_MODEL_PROFILE_ADMISSION", True,
                                  "Admit a new explicit model/effort profile binding; existing profiles and safe return remain")
# Reserved capability keys are visible but cannot be enabled until their actual
# implementation, independent authorization and OFF/ON gates are reviewed.
# In particular, reserving a key does not turn a research question into a feature.
CROSS_ENVIRONMENT_INVENTORY = Feature("cross-environment-inventory", "SKILLTRACE_CROSS_ENVIRONMENT_INVENTORY", False,
                                      "Read-only selected registered project inventory (#59, partial milestone)")
OFFLINE_SELECTION = Feature("offline-selection", "SKILLTRACE_OFFLINE_SELECTION", False,
                            "New offline selection intents and reconnect coordination (#66)", False)
COLLECTION = Feature("collection", "SKILLTRACE_COLLECTION", False,
                     "Pinned Git detection, reviewed scope, graph, logical receipt and standalone workspace package preview (#79, opt-in)")
BEHAVIOR_BASELINE = Feature("behavior-baseline", "SKILLTRACE_BEHAVIOR_BASELINE", False,
                            "User-approved behavioral reference capture, not ordinary Trace", False)
MODEL_REGRESSION_EVALUATION = Feature("model-regression-evaluation", "SKILLTRACE_MODEL_REGRESSION_EVALUATION", False,
                                       "Real-model behavioral comparison; no automatic calls", False)
VERSION_RECONCILIATION = Feature("version-reconciliation", "SKILLTRACE_VERSION_RECONCILIATION", False,
                                 "Version discrepancy choices; research #123 does not set a default", False)
RECIPIENT_CUSTOMIZATION_PREVIEW = Feature("recipient-customization-preview", "SKILLTRACE_RECIPIENT_CUSTOMIZATION_PREVIEW", False,
                                            "User-facing three-way customization preview (#68, #74)", False)
NATIVE_PLUGIN_ONBOARDING = Feature("native-plugin-onboarding", "SKILLTRACE_NATIVE_PLUGIN_ONBOARDING", False,
                                    "Read-only Codex plugin onboarding status (#35, #36 partial milestone)")
AUTOMATIC_MODEL_SELECTION = Feature("automatic-model-selection", "SKILLTRACE_AUTOMATIC_MODEL_SELECTION", False,
                                    "Experimental model-based version selection (#69)", False)
RUNTIME_UI = Feature("runtime-ui", "SKILLTRACE_RUNTIME_UI", False,
                     "Optional lightweight runtime UI (#83)", False)
FEATURES = (HOSTED_CATALOG, HANDBOOK_PILOT, LEGACY_WRITES, SKILL_TRACE_PLUGIN, FEEDBACK_SUBMIT,
            FOCUSED_UPGRADE_ADMISSION, MODEL_PROFILE_ADMISSION, CROSS_ENVIRONMENT_INVENTORY,
            OFFLINE_SELECTION, COLLECTION, BEHAVIOR_BASELINE, MODEL_REGRESSION_EVALUATION,
            VERSION_RECONCILIATION, RECIPIENT_CUSTOMIZATION_PREVIEW, NATIVE_PLUGIN_ONBOARDING,
            AUTOMATIC_MODEL_SELECTION, RUNTIME_UI)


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
    if not feature.implemented:
        return Decision(feature, False, "not_implemented")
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
