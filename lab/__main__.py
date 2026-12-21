import argparse
from datetime import datetime
import os
from pathlib import Path
from benchmark.runner import ROOT
from .experiment import RESULTS, describe, read_config, run
from .maps import CATALOG, generate
from .bounds import bounds
from .registry import RUNNERS


def main():
    os.environ.setdefault("MPLCONFIGDIR", str(ROOT / "build/mpl"))
    parser = argparse.ArgumentParser(description="MAPF-HD research lab")
    commands = parser.add_subparsers(dest="cmd", required=True)
    commands.add_parser("maps")
    commands.add_parser("solvers")
    export = commands.add_parser("export")
    export.add_argument("map", choices=CATALOG)
    export.add_argument("density", type=int)
    export.add_argument("seed", type=int)
    export.add_argument("output", type=Path)
    for name in ("inspect", "plan", "run"):
        cmd = commands.add_parser(name)
        cmd.add_argument("preset", type=Path)
    cmd.add_argument("--out", type=Path)
    cmd.add_argument("--limit", type=int)
    commands.add_parser("snapshot")
    server = commands.add_parser("serve")
    server.add_argument("--port", default=8765, type=int)
    args = parser.parse_args()
    try:
        if args.cmd == "maps":
            for g in CATALOG.values():
                print(
                    f"{g.id:25} {g.width:3} × {g.height:3}   {g.free_count:5} cells   {len(g.goals):2} targets"
                )
        elif args.cmd == "solvers":
            print("\n".join(RUNNERS))
        elif args.cmd == "export":
            import json

            case = generate(args.map, args.density, args.seed)
            print("Lower bounds:", bounds(case))
            with args.output.open("x") as stream:
                json.dump(case.to_json(), stream)
        elif args.cmd == "inspect":
            from .preflight import inspect

            inspect(args.preset)
        elif args.cmd == "plan":
            describe(read_config(args.preset))
        elif args.cmd == "run":
            if args.limit is not None and args.limit < 1:
                parser.error("limit must be positive")
            root = args.out or RESULTS / datetime.now().strftime("lab-%Y%m%d-%H%M%S-%f")
            done = run(args.preset, root.resolve(), args.limit)
            if any(row["status"] in ("crash", "invalid") for row in done.values()):
                parser.error("invalid plan or solver crash, see the run logs")
        else:
            from .dashboard import serve, snapshot

            if args.cmd == "serve":
                serve(args.port)
            else:
                print(snapshot())
    except (ValueError, KeyError, TypeError, OSError, ImportError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
