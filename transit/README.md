# Transit for MAPF-HD

Single-pass Transit with the research C++ core. The executable selects the
control configuration in [main.cpp](main.cpp). The original Python solver
remains at the repository root.

Build and run from this directory using Make and a C++20 compiler.

```sh
make -j4
make test
./build/transit < warehouse.hd > build/solution.plan
head -1 build/solution.plan
```

The example is a 48×48 grid with racks, 16 targets and 75% occupancy
(seed 6107). The expected first line is `solved 69`.

## Instance and plan

The first line gives width and height. The next rows encode the grid from
top to bottom with `.` for free space and `@` for walls. Next come the
agent count N and the target count K, then N start coordinates and K goal
coordinates. Each coordinate pair is x y, zero-based from the top left.
Agent i must reach goal i for i < K. Other agents may finish anywhere.

The first line of the output gives the stop reason and elapsed ticks.
Each following line gives a tick, agent ID and destination x y.
Moves at the same tick are simultaneous. Omitted agents wait. A destination
must be empty at the start of the tick. Exit codes are 0 for solved,
1 for errors and 2 for an incomplete plan.

## Implementation

- [Planner](src/planner.cpp) constructs target routes, selects blockers and executes moves.
- [Search](src/search.cpp) handles reservations and space-time A*.
- [Traffic](src/traffic.cpp) assigns soft directional lane costs and moves idle vacancies toward future demand.
- [Wave](src/wave.cpp) uses bounded reverse searches and locks disjoint exchanges for this tick.
- [Goal access](src/access.cpp) and [precedence](src/precedence.cpp) handle constrained approaches and shared cells.

Transit is heuristic. The driver allows 1,200 ticks up to 96,000 cells
and 2,000 above that. It runs without a wall-clock timeout.
The [original license](../LICENCE.md) applies.
