#!/usr/bin/env python3
"""Latency benchmark for SecretBox MCP tools.

Run the stdio subprocess on synthetic fixtures with a simulated clipboard.
No Keychain reads, system clipboard writes or audit requests.

Usage: python3 mcp-server/bench_tools.py --sizes 50 200 1000 --iterations 12
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import secretbox_mcp as server  # noqa: E402


def make_records(n: int) -> list[dict]:
    records = []
    for i in range(n):
        shared = i % 2 == 0  # half opt-in, half denied
        secret = f"Bench{i:04d}!secret"
        records.append({
            "id": f"bench-{i}",
            "itemType": "database",
            "templateType": "database",
            "clusterID": "relationalDBCredential",
            "name": f"Bench Service {i}",
            "subtitle": f"owner-{i}",
            "notes": "benchmark record",
            "tags": ["env:bench", f"idx:{i}"],
            "fields": [],
            "passwordHash": "bench-hash",
            "passwordFingerprint": "bench-fp",
            "primarySecret": secret,
            "matchReason": None,
            "aiReadable": True if shared else False,
            "fieldMap": {
                "host": f"bench-{i}.internal",
                "port": "5432",
                "database": f"db{i}",
                "engine": "postgres",
                "url": f"postgresql://user:{secret}@bench-{i}.internal:5432/db{i}",
            },
        })
    return records


def spawn_server(size: int):
    env = {name: value for name, value in os.environ.items() if name != "SECRETBOX_SERVER_URL"}
    args = [__file__, "--worker", str(size)]
    return subprocess.Popen(
        [sys.executable, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env,
    )


class Client:
    def __init__(self, proc):
        self.proc = proc
        self.next_id = 1
        send(self.proc, {"jsonrpc": "2.0", "id": 0, "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.proc.stdin.write(json.dumps(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.proc.stdin.flush()


def send(proc, message) -> dict:
    proc.stdin.write(json.dumps(message) + "\n")
    proc.stdin.flush()
    return json.loads(proc.stdout.readline())


def pick_shared_id(records: list[dict]) -> str | None:
    for record in records:
        if server.ai_access_level(record) != "none":
            return record["id"]
    return None


def bench_tool(client: Client, name: str, args: dict, iterations: int) -> dict:
    samples = []
    for sample in range(iterations + 2):  # 2 warmup calls not recorded
        start = time.perf_counter()
        response = send(client.proc, {"jsonrpc": "2.0", "id": client.next_id,
                                      "method": "tools/call",
                                      "params": {"name": name, "arguments": args}})
        elapsed = (time.perf_counter() - start) * 1000
        client.next_id += 1
        if sample >= 2:
            if "error" in response or bool(response["result"].get("isError")) != (args.get("record_id") == "bench-not-found"):
                raise RuntimeError(f"{name} returned an unexpected result")
            samples.append(elapsed)
    return {
        "tool": name,
        "min": min(samples),
        "avg": statistics.mean(samples),
        "p95": sorted(samples)[int(len(samples) * 0.95) - 1 if len(samples) > 1 else 0],
        "max": max(samples),
    }


def in_process_breakdown(records: list[dict]) -> dict:
    """Time the server-side pieces without any subprocess/JSON overhead."""
    def timed(fn, repeat=5):
        best = float("inf")
        for _ in range(repeat):
            start = time.perf_counter()
            fn()
            best = min(best, (time.perf_counter() - start) * 1000)
        return best

    filter_ms = timed(lambda: [r for r in records if server.ai_access_level(r) != "none"])
    redact_ms = timed(lambda: [server.scrub(server.redact_record(r)) for r in records])
    return {
        "records": len(records),
        "ai_filter_ms": round(filter_ms, 3),
        "redact_scrub_ms": round(redact_ms, 3),
    }


def print_table(rows: list[dict]) -> None:
    print(f"  {'tool':<20} {'min':>8} {'avg':>8} {'p95':>8} {'max':>8}  (ms)")
    for row in rows:
        print(f"  {row['tool']:<20} {row['min']:>8.1f} {row['avg']:>8.1f} "
              f"{row['p95']:>8.1f} {row['max']:>8.1f}")


def run_suite(records: list[dict], iterations: int) -> None:
    label = "synthetic vault, simulated clipboard"
    proc = spawn_server(len(records))
    try:
        client = Client(proc)
        shared_id = pick_shared_id(records)
        suites = [
            ("search_credentials", {"query": "bench-"}),
            ("list_credentials", {"limit": 100}),
            ("get_credential(denied)", {"record_id": "bench-not-found"}),
        ]
        if shared_id is not None:
            suites.append(("get_credential", {"record_id": shared_id}))
            suites.append(("copy_password", {"record_id": shared_id}))
        print(f"\n[{label}] vault={len(records)} records "
              f"(shared={sum(1 for r in records if server.ai_access_level(r) != 'none')}), "
              f"{iterations} iterations each")
        for name, args in suites:
            tool = name.split("(")[0]
            print_table([bench_tool(client, tool, args, iterations)])
    finally:
        proc.stdin.close()
        proc.wait(timeout=5)
    print("  breakdown (in-process, best of 5):",
          json.dumps(in_process_breakdown(records)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", type=int, nargs="*", default=[],
                        help="synthetic vault sizes to bench")
    parser.add_argument("--iterations", type=int, default=10)
    parser.add_argument("--worker", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker is not None:
        records = make_records(args.worker)
        server.load_records = lambda: records
        server.copy_concealed = lambda _: True
        server.serve()
        return 0
    if args.iterations < 1 or any(size < 1 for size in args.sizes):
        parser.error("Sizes and iterations must be positive")

    for size in args.sizes or [50, 200]:
        run_suite(make_records(size), args.iterations)

    print("\nmachine note: first call per server process includes Python start; "
          "warmup calls are excluded from samples.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
