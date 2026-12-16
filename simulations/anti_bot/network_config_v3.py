from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True, slots=True)
class NetworkTimingConfig:

    retry_delay: tuple[float, float] = (
        0.5, 5.0
    )

    parallel_delay: tuple[float, float] = (
        0.01, 1.0
    )

    timeout_delay: tuple[float, float] = (
        5.0, 15.0
    )

    timeout_fraction: float = 0.20
    response_loss_fraction: float = 0.30

    def __post_init__(self):

        for name in (
            "retry_delay",
            "parallel_delay",
            "timeout_delay",
        ):

            low, high = getattr(self, name)

            if (
                not isfinite(low)
                or not isfinite(high)
                or low <= 0
                or high < low
            ):
                raise ValueError(name)

        for name in (
            "timeout_fraction",
            "response_loss_fraction",
        ):

            value = getattr(self, name)

            if not 0 <= value <= 1:
                raise ValueError(name)

        if (
            self.timeout_fraction
            + self.response_loss_fraction
            > 1
        ):
            raise ValueError(
                "Invalid retry cause fractions"
            )

    def sample_retry(self, rng):

        roll = rng.random()

        if roll < self.timeout_fraction:

            return (
                rng.uniform(*self.timeout_delay),
                "timeout",
            )

        if roll < (
            self.timeout_fraction
            + self.response_loss_fraction
        ):

            return (
                rng.uniform(*self.retry_delay),
                "response_loss",
            )

        return (
            rng.uniform(*self.retry_delay),
            "other",
        )

    def sample_parallel(self, rng):

        return rng.uniform(
            *self.parallel_delay
        )
