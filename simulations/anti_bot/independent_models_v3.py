from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True, slots=True)
class IndependentRequestProfile:

    premature_rate: tuple[float, float]
    conflict_rate: tuple[float, float]

    burst_rate: tuple[float, float] = (0.0, 0.15)
    burst_size: tuple[int, int] = (2, 5)
    burst_interval: tuple[float, float] = (0.1, 2.0)

    def __post_init__(self):

        for name in (
            "premature_rate",
            "conflict_rate",
            "burst_rate",
        ):

            low, high = getattr(self, name)

            if not 0 <= low <= high <= 1:
                raise ValueError(name)

        low, high = self.burst_size

        if not 2 <= low <= high:
            raise ValueError("burst_size")

        low, high = self.burst_interval

        if not (
            isfinite(low)
            and isfinite(high)
            and 0 < low <= high
        ):
            raise ValueError("burst_interval")


@dataclass(frozen=True, slots=True)
class IndependentRequestParameters:

    premature_rate: float
    conflict_rate: float
    burst_rate: float

    burst_size: tuple[int, int]
    burst_interval: tuple[float, float]


def profile(premature, conflict, **kwargs):

    return IndependentRequestProfile(
        premature_rate=premature,
        conflict_rate=conflict,
        **kwargs,
    )


PLAYER_INDEPENDENT_PROFILES = {

    "P01": profile((0, .02), (0, .01)),
    "P02": profile((0, .05), (0, .02)),
    "P03": profile((0, .08), (0, .03)),
    "P04": profile((.02, .20), (0, .08)),
    "P05": profile((0, .20), (0, .05)),
    "P06": profile((.02, .25), (0, .08)),
    "P07": profile((0, .10), (0, .05)),
    "P08": profile((0, .15), (0, .10)),

    "P09": profile(
        (.05, .35),
        (.05, .30),
        burst_rate=(.05, .35),
    ),

    "P10": profile((0, .03), (0, .02)),
    "P11": profile((0, .05), (0, .02)),
    "P12": profile((0, .05), (0, .02)),
    "P13": profile((.02, .20), (0, .08)),
    "P14": profile((.05, .30), (0, .10)),
    "P15": profile((0, .15), (0, .05)),
    "P16": profile((0, .15), (0, .05)),
    "P17": profile((.02, .20), (0, .08)),

    "P18": profile(
        (.05, .45),
        (.05, .35),
        burst_rate=(.05, .40),
    ),

    "P19": profile((0, .15), (0, .10)),
    "P20": profile((0, .10), (0, .05)),
}


BOT_INDEPENDENT_PROFILES = {

    "B01": profile((0, .30), (0, .10)),
    "B02": profile((0, .20), (0, .10)),
    "B03": profile((0, .20), (0, .10)),

    "B04": profile(
        (.40, 1.0),
        (.20, .90),
        burst_rate=(.30, .95),
        burst_size=(2, 20),
    ),

    "B05": profile((0, .05), (0, .05)),

    "B06": profile(
        (.10, .80),
        (.15, .80),
        burst_rate=(.10, .60),
        burst_size=(2, 10),
    ),

    "B07": PLAYER_INDEPENDENT_PROFILES["P02"],

    "B08": profile(
        (0, .70),
        (0, .50),
        burst_rate=(0, .60),
        burst_size=(2, 10),
    ),

    "B09": profile((0, .30), (0, .15)),
    "B10": profile((0, .30), (0, .10)),
    "B11": profile((0, .30), (0, .10)),
    "B12": profile((0, .30), (0, .10)),
    "B13": profile((0, .05), (0, .05)),
    "B14": profile((0, .05), (0, .03)),

    "B15": PLAYER_INDEPENDENT_PROFILES["P18"],
    "B16": PLAYER_INDEPENDENT_PROFILES["P14"],
}


INDEPENDENT_PROFILES = {
    **PLAYER_INDEPENDENT_PROFILES,
    **BOT_INDEPENDENT_PROFILES,
}


def sample_independent_parameters(model_id, rng):

    config = INDEPENDENT_PROFILES[model_id]

    return IndependentRequestParameters(
        premature_rate=rng.uniform(
            *config.premature_rate
        ),
        conflict_rate=rng.uniform(
            *config.conflict_rate
        ),
        burst_rate=rng.uniform(
            *config.burst_rate
        ),
        burst_size=config.burst_size,
        burst_interval=config.burst_interval,
    )
