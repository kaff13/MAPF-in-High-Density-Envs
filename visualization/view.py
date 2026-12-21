"""Generate a standalone HTML player from an input and verified sparse plan."""

from pathlib import Path
import sys
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from validate import read, validate


def generate(path, solutions, out):
    data = read(path)
    plans = [json.loads(Path(s).read_text()) for s in solutions]
    for plan in plans:
        validate(data, plan)
    if len(plans) > 1:
        plans.reverse()
    payload = json.dumps([*data, plans], separators=(",", ":"))
    out.write_text(
        Path(__file__).with_suffix(".html").read_text().replace("__PAYLOAD__", payload)
    )
    print(out)


if __name__ == "__main__":
    generate(sys.argv[1], [sys.argv[2], *sys.argv[4:]], Path(sys.argv[3]))
