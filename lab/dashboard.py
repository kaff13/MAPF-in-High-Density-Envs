"""Read-only local dashboard. SQLite caches derived views, never the source of truth."""

from contextlib import closing
import errno
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import tempfile
from urllib.parse import parse_qs, urlsplit

from benchmark.artifacts import inside_run
from benchmark.checkpoints import digest
from benchmark.maps import Instance
from benchmark.replay import load_plan, write_paired_replay
from benchmark.reports import read_results, validate_results
from .experiment import RESULTS

WORKSPACE_ID = digest(str(RESULTS.resolve()))


def view(directory, manifest):
    rows = read_results(directory / "results.csv")
    if manifest:
        validate_results(rows, manifest, require_complete=False)
    cases = {}
    for r in rows:
        key, name = r["instance_id"], r["solver"]
        entry = cases.setdefault(
            key,
            {
                "id": key,
                "map": r["map"],
                "d": r["density_pct"],
                "lb": manifest.get("lower_bounds", {}).get(key),
                "bounds": manifest.get("bound_components", {}).get(key),
                "results": {},
            },
        )
        metrics = inside_run(directory, f"metrics/{name}/{key}.json")
        entry["results"][name] = {
            "s": r["status"],
            "t": r["computation_time_s"],
            "m": r["makespan"],
            "info": json.loads(metrics.read_text()) if metrics.is_file() else {},
            "plan": bool(r["plan_path"] and inside_run(directory, r["plan_path"]).is_file()),
            "detail": r["detail"],
        }
    # Old local lab manifests only contain graph distances. Reconstruct
    # stronger bounds without editing any historical run files.
    if manifest.get("dataset_version") == "mapf-hd-lab-v2" and "bound_components" not in manifest:
        from .bounds import bounds

        for case in cases.values():
            path = inside_run(directory, f"instances/{case['id']}.json")
            if path.is_file():
                parts = bounds(Instance.from_json(json.loads(path.read_text())))
                case.update(lb=parts["combined"], bounds=parts)
    names = list(manifest.get("solvers", {})) or sorted({r["solver"] for r in rows})
    horizons = {
        name: options.get("ticks", 300) for name, options in manifest.get("strategies", {}).items()
    }
    if "phans" in names and "max_loop" in manifest.get("phans_parameters", {}):
        horizons["phans"] = manifest["phans_parameters"]["max_loop"]
    return {
        "name": directory.name,
        "horizons": horizons,
        "strict_ticks": manifest.get("profile", {}).get("strict_ticks"),
        "solvers": names,
        "cases": list(cases.values()),
        "base": manifest.get("comparison_baseline", "engineering"),
        "total": len(manifest.get("instance_ids", cases)) * len(names),
        "done": len(rows),
        "timeout": manifest.get("timeout_s", rows[0]["timeout_s"] if rows else 0),
        "started": manifest.get("started_at", ""),
        "finished": manifest.get("finished_at", ""),
        "workers": manifest.get("profile", {}).get("workers", 1),
        "hash": manifest.get("configuration_digest", "")[:10],
    }


def archive():
    from tools.archive_15s import collect

    data = collect()
    cases = []
    for key, row in data.items():
        name, code = key.rsplit("-d", 1)
        cases.append(
            {
                "id": key,
                "map": name,
                "d": int(code[:3]),
                "lb": None,
                "results": {
                    n: {
                        "s": "solved" if v else "timeout",
                        "t": v[0] if v else 15,
                        "m": v[1] if v else None,
                        "info": {},
                        "plan": False,
                    }
                    for n, v in row.items()
                },
            }
        )
    return {
        "name": "2026-11-24 · suite-15s",
        "solvers": list(next(iter(data.values()))),
        "base": "phans",
        "total": 1680,
        "done": 1680,
        "cases": cases,
        "timeout": 15,
        "hash": "b8169abb",
    }


def historical_pairs():
    """Import the two older protocols without pooling different timeout budgets."""
    from tools.archive_15s import read_git

    result = []
    for commit, path, label in [
        (
            "406d4517448b85038429b73ecbf6105e95d64e3a",
            "benchmark/research/phans_bfs/report/results.csv",
            "BFS",
        ),
        (
            "1f451fe9480d01c193ec2fba559a4dc138c2b1b9",
            "benchmark-results/hungarian-report/results.csv",
            "Hungarian",
        ),
    ]:
        with tempfile.TemporaryDirectory() as tmp:
            csv = Path(tmp) / "results.csv"
            csv.write_bytes(read_git(commit + ":" + path))
            rows = read_results(csv)
        for limit in sorted({r["timeout_s"] for r in rows}):
            group = [r for r in rows if r["timeout_s"] == limit]
            ids = sorted({r["instance_id"] for r in group})
            names = sorted({r["solver"] for r in group})
            validate_results(group, {"instance_ids": ids, "solvers": names})
            cases = {}
            for r in group:
                key = r["instance_id"]
                item = cases.setdefault(
                    key, dict(id=key, map=r["map"], d=r["density_pct"], lb=None, results={})
                )
                name = "phans" if r["solver"] == "phans" else label
                item["results"][name] = dict(
                    s=r["status"], t=r["computation_time_s"], m=r["makespan"], info={}, plan=False
                )
            result.append(
                dict(
                    name=f"Архив · {label} · {limit:g} с",
                    solvers=["phans", label],
                    base="phans",
                    total=len(group),
                    done=len(group),
                    cases=list(cases.values()),
                    timeout=limit,
                    hash=commit[:8],
                )
            )
    return result


def index(root=RESULTS):
    root.mkdir(exist_ok=True, parents=True)
    runs, errors = [], []
    with closing(sqlite3.connect(root / "dashboard.sqlite3")) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS runs(name TEXT PRIMARY KEY, version TEXT, payload TEXT)"
        )

        def cached(name, version, build):
            row = db.execute(
                "SELECT payload FROM runs WHERE name=? AND version=?", (name, version)
            ).fetchone()
            if row:
                return json.loads(row[0])
            data = build()
            db.execute(
                "INSERT OR REPLACE INTO runs VALUES (?,?,?)", (name, version, json.dumps(data))
            )
            return data

        for csv in sorted(
            root.glob("*/results.csv"), key=lambda p: p.stat().st_mtime_ns, reverse=True
        ):
            folder = csv.parent
            manifest_path = folder / "run.json"
            if folder.is_symlink() or csv.is_symlink() or manifest_path.is_symlink():
                continue
            try:
                meta = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
                if not meta and folder.name != "pilot-pillars-90":
                    continue
                version = digest([csv.stat().st_mtime_ns, csv.stat().st_size, meta, 4])
                runs.append(cached(folder.name, version, lambda: view(folder, meta)))
            except (ValueError, KeyError, TypeError, OSError) as exc:
                errors.append(f"{folder.name}: {exc}")
        if root == RESULTS:
            from subprocess import CalledProcessError

            try:
                runs.append(cached("@archive", "v1", archive))
                runs.extend(cached("@historical", "v1", historical_pairs))
            except (CalledProcessError, ValueError, OSError):
                errors.append("Архив не загружен. Проверьте наличие веток с отчётами.")
    return {"runs": runs, "errors": errors}


def player(params, root=RESULTS):
    run, case_id, ref, alt = (params[k][0] for k in ("run", "id", "a", "b"))
    if Path(run).name != run or run in (".", "..") or not run:
        raise ValueError("invalid run")
    directory = inside_run(root, run)
    rows = {
        r["solver"]: r
        for r in read_results(directory / "results.csv")
        if r["instance_id"] == case_id
    }
    if ref == alt or ref not in rows or alt not in rows:
        raise ValueError("unknown pair")
    case = Instance.from_json(
        json.loads(inside_run(directory, f"instances/{case_id}.json").read_text())
    )

    def trace(name):
        row = rows[name]
        if not row["plan_path"]:
            return {"solver": name, "frames": [case.starts], "trace_available": False}
        return load_plan(inside_run(directory, row["plan_path"]))

    with tempfile.TemporaryDirectory() as tmp:
        path = write_paired_replay(
            case,
            trace(ref),
            trace(alt),
            Path(tmp) / "pair.html",
            baseline_name=ref,
            candidate_name=alt,
        )
        return path.read_bytes()


def page(data=None):
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    marker = "/*DATA*/ null"
    if template.count(marker) != 1:
        raise ValueError("dashboard template must contain one data placeholder")
    return template.replace(marker, raw)


def snapshot():
    data = index()
    path = RESULTS / "dashboard.html"
    path.write_text(page(data), encoding="utf-8")
    return path


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        mime = "text/html"
        try:
            if url.path == "/":
                payload = page().encode()
            elif url.path == "/data":
                mime = "application/json"
                payload = json.dumps(index(), ensure_ascii=False).encode()
            elif url.path == "/pair":
                payload = player(parse_qs(url.query))
            else:
                return self.send_error(404)
        except (ValueError, KeyError, OSError, TypeError):
            return self.send_error(400, "Invalid run or missing plan")
        self.send_response(200)
        self.send_header("X-MAPF-HD-Workspace", WORKSPACE_ID)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def _dashboard_running(port):
    """Probe only the local UI, without refreshing results or following redirects."""
    try:
        with closing(HTTPConnection("127.0.0.1", port, timeout=1)) as connection:
            connection.request("GET", "/")
            with connection.getresponse() as response:
                if response.status != 200:
                    return False
                workspace = response.getheader("X-MAPF-HD-Workspace")
                if workspace is not None:
                    return workspace == WORKSPACE_ID
                # Older servers load the dashboard template on every request.
                expected = page().encode()
                return response.read(len(expected) + 1) == expected
    except (OSError, HTTPException):
        return False


def serve(port):
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError as error:
        if error.errno != errno.EADDRINUSE:
            raise
        if _dashboard_running(port):
            print(f"Дашборд уже запущен — http://127.0.0.1:{port}/", flush=True)
            return
        raise ValueError(
            f"Порт {port} занят. Для запуска на свободном порту выполните "
            "python -m lab serve --port 0"
        ) from error
    with server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
