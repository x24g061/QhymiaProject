import gzip
import json
import math
from functools import lru_cache

from simulations.anti_bot.analysis.monitor_inference_v3 import (
    MonitorModel,
)

from .live_features import LiveDay, extract_window
from .live_volume import VOLUME_KEYS


MODEL_ALGORITHM = "LIVE-B/ET"
MODEL_SCHEMA = "QHYMIA-LIVE318-V1"
MODEL_MODE = "SHADOW_ONLY"


@lru_cache(maxsize=1)
def feature_keys():
    result = extract_window(
        [LiveDay() for _ in range(14)],
        observation_complete=True,
    )

    return tuple(result)


class LiveMonitorModel(MonitorModel):

    def __init__(self, artifact):

        if artifact["format_version"] != 1:
            raise ValueError("Unsupported model format")

        if artifact["schema"] != MODEL_SCHEMA:
            raise ValueError("Invalid model schema")

        if artifact["algorithm"] != MODEL_ALGORITHM:
            raise ValueError("Invalid algorithm")

        if artifact["mode"] != MODEL_MODE:
            raise ValueError("Invalid operating mode")

        if artifact["observation_days"] != 14:
            raise ValueError("Invalid observation period")

        self.keys = tuple(artifact["features"])
        self.medians = tuple(artifact["medians"])
        self.trees = tuple(artifact["trees"])
        self.threshold = float(artifact["threshold"])

        if self.keys != feature_keys():
            raise ValueError("Feature order mismatch")

        if (
            len(self.keys) != 318
            or len(self.medians) != 318
            or len(self.trees) != 128
        ):
            raise ValueError("Model dimension mismatch")

        if not all(math.isfinite(v) for v in self.medians):
            raise ValueError("Invalid feature median")

        if not (
            math.isfinite(self.threshold)
            and 0 <= self.threshold <= 1.000000000000001
        ):
            raise ValueError("Invalid threshold")

        for tree in self.trees:

            count = len(tree["feature"])

            if count < 1 or any(
                len(tree[key]) != count
                for key in (
                    "left",
                    "right",
                    "threshold",
                    "probability",
                )
            ):
                raise ValueError("Invalid tree dimensions")

            for i in range(count):

                left = tree["left"][i]
                right = tree["right"][i]
                feature = tree["feature"][i]
                probability = tree["probability"][i]

                if not 0 <= probability <= 1:
                    raise ValueError("Invalid node score")

                if left == right == -1:
                    continue

                if not (
                    i < left < count
                    and i < right < count
                    and 0 <= feature < 318
                    and math.isfinite(tree["threshold"][i])
                ):
                    raise ValueError("Invalid tree structure")

    def evaluate(
        self,
        features,
        *,
        observation_days,
        observation_complete=False,
    ):

        if set(features) != set(self.keys):
            raise ValueError("Feature schema mismatch")

        if (
            observation_days != 14
            or observation_complete is not True
            or any(features[name] is None for name in VOLUME_KEYS)
            or features["request_max"] <= 0
        ):
            return {
                "status": "INSUFFICIENT_DATA",
                "score": None,
                "automatic_ban": False,
            }

        score = self.score_vector([
            features[name] for name in self.keys
        ])

        return {
            "status": (
                "SHADOW_REVIEW"
                if score >= self.threshold
                else "SHADOW_MONITOR"
            ),
            "score": score,
            "automatic_ban": False,
        }


def load_live_model(path):

    with gzip.open(path, "rt", encoding="utf-8") as file:
        artifact = json.load(file)

    return LiveMonitorModel(artifact)
