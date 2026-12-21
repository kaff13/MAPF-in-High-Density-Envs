"""Independent validator for synchronous MAPF-HD traces."""

from dataclasses import dataclass

from .maps import Instance, point


@dataclass(frozen=True)
class TraceCheck:
    status: str
    makespan: int | None = None
    detail: str = ""


def check_trace(instance: Instance, frames) -> TraceCheck:
    if frames is None:
        return TraceCheck("unsolved", detail="no trace returned")
    try:
        frames = iter(frames)
    except TypeError:
        return TraceCheck("invalid", detail="trace is not iterable")

    # Keep previous occupancy until every arrival has been checked.
    previous = None
    occupied = set()
    goals = instance.map.goals
    makespan = None
    for tick, raw in enumerate(frames):
        try:
            if type(raw) not in (list, tuple):
                raw = tuple(raw)
            if len(raw) != len(instance.starts):
                return TraceCheck("invalid", detail=f"tick {tick}: wrong agent count")
            frame = list(raw)
            arrivals = set()
            departures = []
            for agent, cell in enumerate(frame):
                # Native traces reuse coordinate tuples. Never trust object
                # identity for lists, user-defined numbers or mutable pairs.
                if previous is not None and cell is previous[agent]:
                    continue
                if not (
                    type(cell) is tuple
                    and len(cell) == 2
                    and type(cell[0]) is int
                    and type(cell[1]) is int
                ):
                    cell = frame[agent] = point(cell)
                if previous is not None and cell == previous[agent]:
                    continue
                if not instance.map.is_free(cell):
                    return TraceCheck(
                        "invalid", detail=f"tick {tick}: agent {agent} outside traversable grid"
                    )
                if cell in arrivals:
                    return TraceCheck("invalid", detail=f"tick {tick}: vertex conflict at {cell}")
                arrivals.add(cell)
                if previous is not None:
                    x, y = previous[agent]
                    if abs(x - cell[0]) + abs(y - cell[1]) != 1:
                        return TraceCheck(
                            "invalid", detail=f"tick {tick}: non-adjacent move by agent {agent}"
                        )
                    if cell in occupied:
                        return TraceCheck(
                            "invalid",
                            detail=f"tick {tick}: following conflict by agent {agent} at {cell}",
                        )
                    departures.append(previous[agent])
        except (TypeError, ValueError, OverflowError):
            return TraceCheck("invalid", detail=f"tick {tick}: expected integer cell pairs")
        if previous is None and tuple(frame) != instance.starts:
            return TraceCheck("invalid", detail="tick 0: starts or agent order differ")
        occupied.difference_update(departures)
        occupied.update(arrivals)
        if makespan is None and tuple(frame[: len(goals)]) == goals:
            makespan = tick
        previous = frame
    if makespan is None:
        return TraceCheck("unsolved", detail="trace ended before all goals were reached")
    return TraceCheck("solved", makespan)
