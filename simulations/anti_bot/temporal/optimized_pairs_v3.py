from math import isfinite

from .autocorrelation_v3 import (
    LAGS,
    PairStatistics,
    LagStatistics,
    AutocorrelationStatistics,
)

from .repetition_v3 import (
    GROUPS,
    REST_THRESHOLDS,
    RepetitionPair,
    SegmentedRepetition,
    RepetitionStatistics,
    RepetitionStreamingCollector,
)


class FastPairStatistics(PairStatistics):

    def consume(self, x, y):

        if not (
            isfinite(x)
            and isfinite(y)
            and x >= 0
            and y >= 0
        ):
            raise ValueError("Invalid pair")

        self.consume_validated(x, y)

    def consume_validated(self, x, y):

        count = self.count + 1
        self.count = count

        dx = x - self.mean_x
        dy = y - self.mean_y

        self.mean_x += dx / count
        self.mean_y += dy / count

        self.m2_x += dx * (x - self.mean_x)
        self.m2_y += dy * (y - self.mean_y)

        self.covariance_sum += dx * (
            y - self.mean_y
        )


class FastLagStatistics(LagStatistics):

    def __init__(self):

        super().__init__()

        self.pairs = {
            lag: FastPairStatistics()
            for lag in LAGS
        }

    def consume(self, interval):

        if not isfinite(interval) or interval < 0:
            raise ValueError("Invalid interval")

        history = self.history
        length = len(history)
        pairs = self.pairs

        for lag in LAGS:

            if length < lag:
                break

            pairs[lag].consume_validated(
                history[-lag],
                interval,
            )

        history.append(interval)
        self.count += 1


class FastRepetitionPair(RepetitionPair):

    def __init__(self):

        super().__init__()

        self.statistics = FastPairStatistics()

    def consume(self, x, y):

        if not (
            isfinite(x)
            and isfinite(y)
            and x >= 0
            and y >= 0
        ):
            raise ValueError("Invalid pair")

        self.consume_validated(x, y)

    def consume_validated(self, x, y):

        self.statistics.consume_validated(x, y)

        difference = abs(x - y)
        matches = self.matches

        if difference <= 1.0:
            matches[3] += 1

            if difference <= 0.5:
                matches[2] += 1

                if difference <= 0.1:
                    matches[1] += 1

                    if difference <= 0.01:
                        matches[0] += 1


class FastSegmentedRepetition(SegmentedRepetition):

    def __init__(self, threshold):

        super().__init__(threshold)

        self.pairs = {
            lag: FastRepetitionPair()
            for lag in LAGS
        }

    def consume(self, interval):

        if not isfinite(interval) or interval < 0:
            raise ValueError("Invalid interval")

        self.total_intervals += 1

        history = self.history

        if interval >= self.threshold:

            self.excluded_intervals += 1
            history.clear()
            self.current_segment_length = 0

            return

        self.accepted_intervals += 1

        segment_length = self.current_segment_length

        if segment_length == 0:
            self.segment_count += 1

        length = len(history)
        pairs = self.pairs
        expected = self.expected_pairs

        for lag in LAGS:

            if segment_length >= lag:
                expected[lag] += 1

            if length >= lag:

                pairs[lag].consume_validated(
                    history[-lag],
                    interval,
                )

        history.append(interval)

        segment_length += 1
        self.current_segment_length = segment_length

        if segment_length > self.longest_segment:
            self.longest_segment = segment_length


class FastAutocorrelationStatistics(
    AutocorrelationStatistics
):

    def __init__(self):

        super().__init__()

        self.groups = {
            group: FastLagStatistics()
            for group in GROUPS
        }


class FastRepetitionStatistics(
    RepetitionStatistics
):

    def __init__(self):

        super().__init__()

        self.groups = {
            group: {
                threshold: FastSegmentedRepetition(
                    threshold
                )
                for threshold in REST_THRESHOLDS
            }
            for group in GROUPS
        }


class OptimizedPairStreamingCollector(
    RepetitionStreamingCollector
):

    def __init__(self):

        super().__init__()

        self.autocorrelation = (
            FastAutocorrelationStatistics()
        )

        self.repetition = (
            FastRepetitionStatistics()
        )
