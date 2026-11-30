"""Camera time and teaching holds, in seconds from the start of each chapter."""

import numpy as np

CARD = 3.6
FIRST_HOLD = 2.8
SECOND_HOLD = 3.4


def markers(end):
    moving = end - CARD - FIRST_HOLD - SECOND_HOLD
    first = CARD + 0.205 * moving
    second = CARD + 0.70 * moving + FIRST_HOLD
    return first, second


def eased_travel(elapsed, duration):
    # Cruise at constant speed, with half-second ramps into and out of each stop.
    t = np.clip(elapsed, 0, duration)
    ramp = 0.62
    if t < ramp:
        distance = 0.5 * t * t / ramp
    elif t > duration - ramp:
        distance = duration - ramp - 0.5 * (duration - t) ** 2 / ramp
    else:
        distance = t - ramp / 2
    return distance / (duration - ramp)


def flight_pose(seconds, end, shape):
    # Last approach pose that keeps every doorway corner above the caption.
    gate = {"120-cell": 0.159, "tesseract": 0.115, "5-cell": 0.098, "16-cell": 0.069}[shape]
    first, second = markers(end)
    if seconds <= first:
        return gate * eased_travel(seconds - CARD, first - CARD)
    if seconds < first + FIRST_HOLD:
        return gate
    if seconds <= second:
        return gate + (0.655 - gate) * eased_travel(
            seconds - first - FIRST_HOLD, second - first - FIRST_HOLD
        )
    if seconds < second + SECOND_HOLD:
        return 0.655
    return 0.655 + 0.345 * eased_travel(seconds - second - SECOND_HOLD, end - second - SECOND_HOLD)
