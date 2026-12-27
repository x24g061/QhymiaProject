import gzip
import json
import math
import struct


CATALOG_FINGERPRINT = (
    "5f344c25b579d380c0f3b409be3fea8b"
    "014d868e793f1a914add1b1adeaa25c2"
)

FLOAT32 = struct.Struct("f")


def cast_float32(value):
    return FLOAT32.unpack(
        FLOAT32.pack(value)
    )[0]


class MonitorModel:
    def __init__(self, artifact):
        if artifact["format_version"] != 1:
            raise ValueError("Unsupported model format")

        if artifact["catalog_fingerprint"] != CATALOG_FINGERPRINT:
            raise ValueError("Invalid catalog fingerprint")

        self.keys = tuple(artifact["features"])
        self.medians = tuple(artifact["medians"])
        self.threshold = float(artifact["threshold"])
        self.trees = tuple(artifact["trees"])

        if (
            len(self.keys) != 1342
            or len(set(self.keys)) != 1342
            or len(self.medians) != 1342
            or len(self.trees) != 128
        ):
            raise ValueError("Invalid model dimensions")

        if not all(math.isfinite(v) for v in self.medians):
            raise ValueError("Invalid median")

        if (
            not math.isfinite(self.threshold)
            or not 0 <= self.threshold <= 1.000000000000001
        ):
            raise ValueError("Invalid threshold")

        for tree in self.trees:
            count = len(tree["feature"])

            if count < 1 or any(
                len(tree[key]) != count
                for key in (
                    "left", "right",
                    "threshold", "probability",
                )
            ):
                raise ValueError("Invalid tree dimensions")

            for i in range(count):
                left = tree["left"][i]
                right = tree["right"][i]
                feature = tree["feature"][i]
                probability = tree["probability"][i]

                if not 0 <= probability <= 1:
                    raise ValueError("Invalid tree score")

                if left == right == -1:
                    continue

                if not (
                    i < left < count
                    and i < right < count
                    and 0 <= feature < 1342
                    and math.isfinite(tree["threshold"][i])
                ):
                    raise ValueError("Invalid tree structure")

    def score_vector(self, values):
        if len(values) != len(self.keys):
            raise ValueError("Invalid vector size")

        vector = []

        for value, median in zip(values, self.medians):
            if value is None:
                value = median

            if (
                type(value) not in (int, float)
                or not math.isfinite(value)
            ):
                raise ValueError("Invalid feature value")

            vector.append(cast_float32(value))

        total = 0.0

        for tree in self.trees:
            node = 0

            while tree["left"][node] != -1:
                feature = tree["feature"][node]

                if vector[feature] <= tree["threshold"][node]:
                    node = tree["left"][node]
                else:
                    node = tree["right"][node]

            total += tree["probability"][node]

        return total / len(self.trees)

    def evaluate(
        self,
        features,
        *,
        observation_days,
        observation_complete,
    ):
        if set(features) != set(self.keys):
            raise ValueError("Feature schema mismatch")

        if (
            observation_days != 14
            or observation_complete is not True
            or all(value is None for value in features.values())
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
                "REVIEW"
                if score >= self.threshold
                else "MONITOR"
            ),
            "score": score,
            "automatic_ban": False,
        }


def load_monitor_model(path):
    with gzip.open(path, "rt", encoding="utf-8") as file:
        artifact = json.load(file)

    return MonitorModel(artifact)
