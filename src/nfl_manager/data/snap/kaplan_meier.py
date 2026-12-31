"""Shared right-censored gain-tail calculations for snap models."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import random

    from nfl_manager.data.play_interfaces import PlayRecord


def survival_by_threshold(records: list[PlayRecord], thresholds: tuple[int, ...]) -> dict[int, float]:
    """Estimate gain survival, treating touchdown gains as censored at the goal line.

    Event ties remain in the inclusive tail and events are processed before
    censors at the same time.

    Returns:
        Survival probability at each requested threshold.
    """
    events: dict[int, int] = defaultdict(int)
    censors: dict[int, int] = defaultdict(int)
    for record in records:
        if record.touchdown:
            censors[record.yardline_100] += 1
        else:
            events[record.yards_gained] += 1
    risk = len(records)
    survival = 1.0
    result: dict[int, float] = {}
    times = sorted(events.keys() | censors.keys())
    cursor = 0
    for threshold in thresholds:
        while cursor < len(times) and times[cursor] < threshold:
            time = times[cursor]
            event_count = events.get(time, 0)
            if event_count and risk:
                survival *= (risk - event_count) / risk
            risk -= event_count + censors.get(time, 0)
            cursor += 1
        result[threshold] = max(0.0, survival)
    return result


def conditional_continuation(
    survival: dict[int, float], donor_goal_distance: int, recipient_goal_distance: int, rng: random.Random
) -> int:
    """Draw a censored donor's latent gain conditional on passing its censor point.

    Remaining survival mass is assigned to the recipient goal line, matching
    the physical cap used by scoring when the observed support ends.

    Returns:
        The sampled latent gain, capped at the recipient goal line.
    """
    start = donor_goal_distance + 1
    denominator = survival.get(start, 0.0)
    if denominator <= 0 or recipient_goal_distance <= donor_goal_distance:
        return recipient_goal_distance
    draw = rng.random() * denominator
    previous = denominator
    for gain in range(start, recipient_goal_distance):
        current = survival.get(gain + 1, previous)
        event_mass = max(0.0, previous - current)
        if draw < event_mass:
            return gain
        draw -= event_mass
        previous = current
    return recipient_goal_distance
