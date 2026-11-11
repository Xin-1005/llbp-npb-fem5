import csv
import math
import re
import sys
from pathlib import Path

from validate_npb_run import validate_run


STAT_LINE = re.compile(
    r"^(\S+)\s+([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)\b"
)
VECTOR_STAT = re.compile(r"_(\d+)::([A-Za-z]+)$")


def read_last_stats_block(path: Path) -> dict[str, float]:
    text = path.read_text(encoding="utf-8", errors="replace")
    blocks = re.split(
        r"^---------- Begin Simulation Statistics ----------\s*$",
        text,
        flags=re.MULTILINE,
    )
    if len(blocks) < 2:
        raise ValueError(f"No gem5 statistics block found in {path}")
    if "---------- End Simulation Statistics   ----------" not in blocks[-1]:
        raise ValueError(f"Incomplete final statistics block in {path}")

    stats: dict[str, float] = {}
    for line in blocks[-1].splitlines():
        match = STAT_LINE.match(line)
        if match:
            stats[match.group(1)] = float(match.group(2))
    return stats


def one_stat(stats: dict[str, float], name: str, suffix: str) -> float:
    matches = [
        value
        for key, value in stats.items()
        if (key == suffix or key.endswith(f".{suffix}"))
        and ".thread_" not in key
    ]
    if len(matches) != 1:
        raise ValueError(
            f"Expected exactly one {suffix} statistic in {name}, found {len(matches)}"
        )
    return matches[0]


def branch_stat_total(stats: dict[str, float], stat: str, source: Path) -> float:
    marker = f".branchPred.{stat}"
    typed_values: dict[int, list[float]] = {}
    thread_totals: dict[int, float] = {}
    scalar_values: list[float] = []

    for key, value in stats.items():
        position = key.find(marker)
        if position < 0:
            continue
        tail = key[position + len(marker) :]
        if not tail:
            scalar_values.append(value)
            continue
        if tail == "::total":
            thread_totals[0] = value
            continue
        match = VECTOR_STAT.fullmatch(tail)
        if match:
            thread = int(match.group(1))
            category = match.group(2)
            if category.lower() == "total":
                thread_totals[thread] = value
            else:
                typed_values.setdefault(thread, []).append(value)

    if thread_totals:
        return sum(thread_totals.values())
    if typed_values:
        return sum(sum(values) for values in typed_values.values())
    if scalar_values:
        if len(scalar_values) == 1:
            return scalar_values[0]
        raise ValueError(f"Multiple scalar {stat} counters found in {source}")
    raise ValueError(f"Could not find branch predictor statistic {stat} in {source}")


def collect_run(stats_path: Path) -> dict[str, object]:
    validate_run(stats_path.parent)
    stats = read_last_stats_block(stats_path)
    instructions = one_stat(stats, str(stats_path), "simInsts")
    branch_mispredictions = branch_stat_total(stats, "mispredicted", stats_path)
    predictor_mispredictions = branch_stat_total(
        stats, "mispredictDueToPredictor", stats_path
    )
    direct_cond_mispredictions = one_stat(
        stats, str(stats_path),
        "branchPred.mispredictDueToPredictor_0::DirectCond",
    )
    ipc = one_stat(stats, str(stats_path), "core.ipc")
    cpi = one_stat(stats, str(stats_path), "core.cpi")

    values = (instructions, branch_mispredictions, predictor_mispredictions,
              direct_cond_mispredictions, ipc, cpi)
    if not all(math.isfinite(value) and value >= 0 for value in values):
        raise ValueError(f"Nonfinite or negative statistics in {stats_path}")
    if instructions <= 0 or ipc <= 0 or cpi <= 0:
        raise ValueError(f"Instructions, IPC and CPI must be positive in {stats_path}")
    if not direct_cond_mispredictions <= predictor_mispredictions <= branch_mispredictions:
        raise ValueError(f"Inconsistent misprediction counts in {stats_path}")

    predictor = stats_path.parent.name
    benchmark = stats_path.parent.parent.name
    return {
        "benchmark": benchmark,
        "predictor": predictor,
        "instructions": int(instructions),
        "overall_branch_mispredictions": int(branch_mispredictions),
        "overall_branch_mpki": branch_mispredictions * 1000.0 / instructions,
        "predictor_attributed_mispredictions": int(predictor_mispredictions),
        "predictor_attributed_mpki": predictor_mispredictions * 1000.0 / instructions,
        "direct_cond_predictor_mispredictions": int(direct_cond_mispredictions),
        "direct_cond_predictor_mpki": direct_cond_mispredictions * 1000.0 / instructions,
        "ipc": ipc,
        "cpi": cpi,
    }


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--check-run":
        collect_run(Path(sys.argv[2]) / "stats.txt")
        return
    if len(sys.argv) != 2:
        raise SystemExit(f"Usage: {Path(sys.argv[0]).name} <results directory>")

    results_dir = Path(sys.argv[1]).resolve()
    stats_files = sorted(results_dir.glob("*/*/stats.txt"))
    if not stats_files:
        raise SystemExit(f"No run statistics found under {results_dir}")

    rows = [collect_run(path) for path in stats_files]
    csv_path = results_dir / "summary.csv"
    fields = list(rows[0].keys())
    with csv_path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {csv_path}")


if __name__ == "__main__":
    main()
