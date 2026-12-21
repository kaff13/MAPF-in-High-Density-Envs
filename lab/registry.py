"""Registry for experiments, including native solvers built in separate modules."""
from benchmark.runner import Solver
from brap import solvers as br
from . import solvers as hd

REGISTRY = hd.REGISTRY | br.REGISTRY
STRATEGIES = hd.STRATEGIES | br.STRATEGIES

# A comparison budget, separate from the historical strategy inventory.
RUNNERS = REGISTRY | {"phans_time": Solver("phans_time")}
