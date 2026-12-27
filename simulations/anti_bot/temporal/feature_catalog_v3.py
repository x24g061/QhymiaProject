from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from random import Random
from unittest.mock import patch
import json

from .. import simulator_v3
from ..player_models import ACTIONS, PlayerParameters

from .transition_v3 import TransitionStreamingCollector
from .unified_features_v3 import (
    extract_unified_features,
    validate_unified,
)


@dataclass(frozen=True)
class FeatureCatalog:
    candidate: tuple
    style: tuple
    diagnostic: tuple
    context: tuple
    asset: tuple

    @property
    def behavior(self):
        return tuple(sorted(
            self.candidate + self.style + self.diagnostic
        ))

    @property
    def fingerprint(self):
        payload = {
            name: getattr(self, name)
            for name in (
                "candidate",
                "style",
                "diagnostic",
                "context",
                "asset",
            )
        }
        return sha256(
            json.dumps(
                payload,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()


STYLE_FIELDS = frozenset(
    [f"{action}_share" for action in ACTIONS]
    + ["same_action_transition_fraction", "J01"]
)


def behavior_role(name):
    if name in STYLE_FIELDS:
        return "style"

    if name.startswith("transition_") and "_n1_" in name:
        return "style"

    if name.startswith("change_") and any(
        f"_{metric}_" in name
        for metric in (
            "cp02_gradual",
            "cp05_recovered",
            "cp08_active",
        )
    ):
        return "diagnostic"

    return "candidate"


@lru_cache(maxsize=1)
def get_feature_catalog():
    # Trusted, deterministic reference observation.
    # Never construct the catalog from training input.
    parameters = PlayerParameters(
        0, 0, 0, 0, 0, "normal", (1, 1, 1, 1)
    )

    with patch.object(
        simulator_v3,
        "SafeStreamingCollector",
        TransitionStreamingCollector,
    ):
        observation = simulator_v3.simulate_day_v3(
            parameters, 0, 0, Random(0)
        )

    reference = extract_unified_features((observation,))

    roles = {
        "candidate": [],
        "style": [],
        "diagnostic": [],
    }

    for name in reference.behavior:
        roles[behavior_role(name)].append(name)

    catalog = FeatureCatalog(
        candidate=tuple(sorted(roles["candidate"])),
        style=tuple(sorted(roles["style"])),
        diagnostic=tuple(sorted(roles["diagnostic"])),
        context=tuple(sorted(reference.context)),
        asset=tuple(sorted(reference.asset)),
    )

    actual = (
        len(catalog.candidate),
        len(catalog.style),
        len(catalog.diagnostic),
        len(catalog.context),
        len(catalog.asset),
    )

    expected = (1342, 34, 72, 344, 58)

    if actual != expected:
        raise ValueError(
            f"Catalog schema mismatch: {actual} != {expected}"
        )

    return catalog


def validate_catalog(features):
    validate_unified(features)
    catalog = get_feature_catalog()

    for name in ("behavior", "context", "asset"):
        expected = set(getattr(catalog, name))
        actual = set(getattr(features, name))

        if actual != expected:
            raise ValueError(
                f"{name} schema mismatch: "
                f"unexpected={sorted(actual - expected)}, "
                f"missing={sorted(expected - actual)}"
            )

    return catalog


def split_feature_roles(features):
    catalog = validate_catalog(features)

    result = {
        role: {
            name: features.behavior[name]
            for name in getattr(catalog, role)
        }
        for role in (
            "candidate",
            "style",
            "diagnostic",
        )
    }

    result["context"] = {
        name: features.context[name]
        for name in catalog.context
    }

    result["asset"] = {
        name: features.asset[name]
        for name in catalog.asset
    }

    return result


def model_inputs(features):
    catalog = validate_catalog(features)

    return {
        name: features.behavior[name]
        for name in catalog.candidate
    }
