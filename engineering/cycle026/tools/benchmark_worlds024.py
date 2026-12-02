#!/usr/bin/env python3
"""Measure ordinary paid auto simulation ticks; this is not an FPS benchmark.

Run the same command before and after a planner change with different --output
paths. Terrain generation, checkpoint encoding and optional cProfile runs are
outside the timed ticks. No extra units, credits, orders or resource are added.
"""
from __future__ import annotations

import argparse
import cProfile
import hashlib
import json
import os
from pathlib import Path
import platform
import pstats
import statistics
import sys
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pulsarark_lab.battle_state import encode
from pulsarark_lab.planetary_autopilot import apply_side
from pulsarark_lab.planetary_terrain import operation_for


def source_hashes():
    names = ("rts_strategy", "planetary_tactics", "planetary_operations",
             "planetary_movement", "planetary_battlefield", "planetary_factions")
    return {name: hashlib.sha256((ROOT / "pulsarark_lab" / (name + ".py")).read_bytes()).hexdigest()
            for name in names}


def distribution(values):
    ordered = sorted(values)
    return {"count": len(values), "total_seconds": sum(values),
            "mean_seconds": statistics.mean(values), "median_seconds": statistics.median(values),
            "p95_seconds": ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))],
            "maximum_seconds": max(values)} if values else {}


def ordinary_case(size, ticks, body, profile):
    start = time.perf_counter()
    op = operation_for(body, "rocky", ruleset=10, profile=profile, size=size)
    generation = time.perf_counter() - start
    samples = []
    for _ in range(ticks):
        if op.winner is not None:
            break
        cpu_start = time.process_time()
        start = time.perf_counter()
        human_orders = apply_side(op, "human", "auto")
        after_human = time.perf_counter()
        android_orders = apply_side(op, "android", "auto")
        after_android = time.perf_counter()
        op.step()
        after_step = time.perf_counter()
        sample = {"tick": op.tick, "human_planner_seconds": after_human - start,
                  "android_planner_seconds": after_android - after_human,
                  "simulation_step_seconds": after_step - after_android,
                  "wall_seconds": after_step - start,
                  "cpu_seconds": time.process_time() - cpu_start,
                  "orders": [human_orders, android_orders], "entity_count": len(op.entities)}
        samples.append(sample)
        print(json.dumps({"size": size, **sample}), flush=True)
    return {"size": size, "requested_ticks": ticks, "completed_ticks": op.tick,
            "generation_seconds": generation, "terrain_blockers": len(op.blocked),
            "final_entity_count": len(op.entities), "winner": op.winner,
            "checkpoint_sha256": hashlib.sha256(encode(op).encode()).hexdigest(),
            "wall": distribution([s["wall_seconds"] for s in samples]),
            "cpu": distribution([s["cpu_seconds"] for s in samples]),
            "planner": distribution([s["human_planner_seconds"] + s["android_planner_seconds"] for s in samples]),
            "simulation_step": distribution([s["simulation_step_seconds"] for s in samples]),
            "samples": samples}


def profiled_case(size, ticks, body, profile):
    op = operation_for(body, "rocky", ruleset=10, profile=profile, size=size)
    profiler = cProfile.Profile()
    profiler.enable()
    for _ in range(ticks):
        if op.winner is not None:
            break
        apply_side(op, "human", "auto")
        apply_side(op, "android", "auto")
        op.step()
    profiler.disable()
    stats = pstats.Stats(profiler)
    rows = []
    watched = {"_regions", "_world_regions", "_spatial_build_cells", "_world_build_cells",
               "_world_distances", "visible_distances", "_walk_distances", "_rally_distances",
               "_base_routes_open", "buildable", "_set_factory_rallies"}
    planning_rows = []
    for (filename, line, name), (primitive, calls, own, cumulative, _) in stats.stats.items():
        if "pulsarark_lab" in filename:
            row = {"function": f"{Path(filename).name}:{line}:{name}",
                   "calls": calls, "primitive_calls": primitive,
                   "own_seconds": own, "cumulative_seconds": cumulative}
            rows.append(row)
            if name in watched:
                planning_rows.append(row)
    return {"size": size, "completed_ticks": op.tick,
            "instrumented_seconds": stats.total_tt,
            "top_cumulative": sorted(rows, key=lambda r: -r["cumulative_seconds"])[:25],
            "planning_functions": sorted(planning_rows, key=lambda r: -r["cumulative_seconds"]),
            "note": "Instrumented diagnostic run; do not compare these seconds with ordinary samples."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", type=int, nargs="+", default=[64, 128, 192])
    parser.add_argument("--ticks", type=int, default=16)
    parser.add_argument("--body", default="benchmark-world024")
    parser.add_argument("--profile", default="earthlike_valley")
    parser.add_argument("--label", default="measured")
    parser.add_argument("--profile-size", type=int, default=0)
    parser.add_argument("--profile-ticks", type=int, default=12)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.ticks < 1 or args.profile_ticks < 1 or any(s not in (64, 128, 192) for s in args.sizes):
        parser.error("positive ticks and sizes 64/128/192 are required")
    if args.profile_size not in (0, 64, 128, 192):
        parser.error("profile-size must be 0, 64, 128 or 192")
    cpu_model = next((line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                      if line.startswith("model name")), "unknown") if Path("/proc/cpuinfo").exists() else platform.processor()
    report = {"schema": 1, "label": args.label,
              "captured_utc": datetime.now(timezone.utc).isoformat(),
              "scope": {"ruleset": 10, "body": args.body, "profile": args.profile,
                        "factions": {"human": "ark", "android": "meridian"},
                        "mode": "ordinary auto for both sides; 16 command-unit budget each",
                        "clocks": "perf_counter wall time and process_time CPU; each size is measured once in listed order",
                        "units_or_credits_injected": False, "rendering_measured": False,
                        "network_or_database_measured": False,
                        "limitations": "One deterministic opening per size; not match balance, late armies, FPS, Android or concurrent-client capacity."},
              "hardware": {"platform": platform.platform(), "machine": platform.machine(),
                           "python": sys.version, "cpu_model": cpu_model,
                           "logical_cpu_count": os.cpu_count(),
                           "available_cpu_affinity": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
                           "load_average_start": os.getloadavg() if hasattr(os, "getloadavg") else None},
              "source_sha256_start": source_hashes(), "cases": []}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    for size in args.sizes:
        report["cases"].append(ordinary_case(size, args.ticks, args.body, args.profile))
        args.output.write_text(json.dumps(report, indent=2) + "\n")
    if args.profile_size:
        report["profile"] = profiled_case(args.profile_size, args.profile_ticks, args.body, args.profile)
    report["source_sha256_end"] = source_hashes()
    report["sources_unchanged_during_run"] = report["source_sha256_start"] == report["source_sha256_end"]
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"output": str(args.output), "complete": True}), flush=True)


if __name__ == "__main__":
    main()
