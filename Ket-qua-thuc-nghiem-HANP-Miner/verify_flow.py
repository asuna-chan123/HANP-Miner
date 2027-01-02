"""Independent verification using maximum flow and exact rational arithmetic."""
from collections import Counter, deque
from decimal import Decimal
from fractions import Fraction
from itertools import combinations, product
import argparse
import json
from pathlib import Path
from random import Random
import subprocess

from run_benchmark import BIN, DATA, LOG, OUT, SEED, dump, signature

MODES = ("netgap", "dfom_seq", "dfom_idx", "dfom_bound", "dfom_full")


def max_flow_support(sequence, pattern, gap):
    # Split each (layer, position) vertex into in/out halves with capacity 1.
    # A position at different layers is represented by different vertices.
    graph = [{}, {}]
    layers = []
    for symbol in pattern:
        layer = {}
        for i, char in enumerate(sequence):
            if char == symbol:
                layer[i] = len(graph)
                graph.extend([{}, {}])
        if not layer:
            return 0
        layers.append(layer)

    def edge(start, end):
        graph[start][end] = 1
        graph[end].setdefault(start, 0)

    for layer in layers:
        for node in layer.values():
            edge(node, node + 1)
    for node in layers[0].values():
        edge(0, node)
    for node in layers[-1].values():
        edge(node + 1, 1)
    for left, right in zip(layers, layers[1:]):
        for i, u in left.items():
            for j, v in right.items():
                if gap[0] <= j - i - 1 <= gap[1]:
                    edge(u + 1, v)

    count = 0
    while True:
        parents = {0: None}
        queue = deque([0])
        while queue and 1 not in parents:
            node = queue.popleft()
            for neighbor, residual in graph[node].items():
                if residual and neighbor not in parents:
                    parents[neighbor] = node
                    queue.append(neighbor)
        if 1 not in parents:
            return count
        here = 1
        while here:
            prev = parents[here]
            graph[prev][here] -= 1
            graph[here][prev] += 1
            here = prev
        count += 1


def valid_patterns(row, gap):
    for length in range(1, len(row) + 1):
        if 1 + (length - 1) * (gap[0] + 1) > len(row):
            break
        for indices in combinations(range(len(row)), length):
            if all(gap[0] <= b - a - 1 <= gap[1] for a, b in zip(indices, indices[1:])):
                yield "".join(row[i] for i in indices)


def format_score(score):
    scaled = score * 10**9
    units = (2 * scaled.numerator + scaled.denominator) // (2 * scaled.denominator)
    return f"{units//10**9}.{units%10**9:09d}"


def oracle(sequences, gap, k, weights):
    exact_weights = {char: Fraction(weight) for char, weight in weights.items()}
    # Build the candidate universe by position tuples, independent of both CLI bounds.
    patterns = set().union(*(set(valid_patterns(s, gap)) for s in sequences))
    supports = {p: tuple(max_flow_support(s, p, gap) for s in sequences) for p in patterns}
    w = {p: sum(exact_weights[c] for c in p) for p in patterns}
    scores = {p: sum(supports[p]) * w[p] / len(p) for p in patterns}
    rows = [(p, format_score(scores[p]), sum(supports[p])) for p in patterns]
    rows.sort(key=lambda r: (-Decimal(r[1]), -r[2], r[0]))
    return rows[:k], supports, w, scores


def audit_bounds(sequences, gap, supports, weights, scores):
    if not supports:
        return Counter()
    H = 1 + (max(map(len, sequences)) - 1) // (gap[0] + 1)
    wmax = max(weights[p] for p in supports if len(p) == 1)
    counts = Counter()
    per_pattern = {}
    for p, actual in supports.items():
        if len(p) == 1:
            by_seq = actual
        else:
            by_seq = tuple(min(a, b) for a, b in zip(supports[p[:-1]], supports[p[1:]]))
        running = sum(by_seq)
        init = running
        assert len(p) <= H and scores[p] <= running * weights[p] / len(p)
        counts["candidate_bounds"] += 1
        for observed, upper in zip(actual, by_seq):
            assert observed <= upper
            counts["sequence_bound_checks"] += 1
            running += observed - upper
            assert sum(actual) <= running <= init
            counts["early_stop_states"] += 1
        per_pattern[p] = by_seq

    # For each extension Q, enumerate its contiguous subpatterns P.
    for q, actual in supports.items():
        for p in {q[i:j] for i in range(len(q)) for j in range(i + 1, len(q) + 1)}:
            upper = per_pattern[p]
            assert all(real <= cap for real, cap in zip(actual, upper))
            assert sum(actual) <= sum(upper)
            h = sum(upper) * (weights[p] + (H - len(p)) * wmax) / H
            assert scores[q] <= h <= sum(upper) * wmax
            counts["branch_bounds"] += 1
    return counts


def cli(file, gap, k, weights, mode, bound, compress=True):
    cmd = [str(BIN), str(file), str(gap[0]), str(gap[1]), str(k), mode, "--bound", bound,
           "--util", ",".join(f"{c}={w}" for c, w in weights.items()), "--json"]
    if not compress:
        cmd.append("--no-compress")
    ran = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if ran.returncode:
        return None, dict(code=ran.returncode, message=ran.stderr.strip())
    payload = json.loads(ran.stdout, parse_float=Decimal)
    result = []
    for rank, row in enumerate(payload["patterns"], 1):
        assert rank == row["rank"]
        result.append((row["motif"], f"{row['au']:.9f}", row["support"]))
    assert payload["summary"]["returned"] == len(result)
    return result, None


def workloads(manifest):
    for length in range(1, 7):
        for char_tuple in product("ab", repeat=length):
            sequence = "".join(char_tuple)
            for gap in ((0, 0), (0, 2), (1, 3)):
                yield f"binary_{sequence}_{gap[0]}_{gap[1]}", [sequence], gap, 100, {"a": "1", "b": "2.125"}
    rng = Random(SEED)
    for i in range(75):
        alpha = "abcd" if i % 3 == 0 else "abc"
        sequences = ["".join(rng.choices(alpha, k=rng.randrange(1, 9))) for _ in range(rng.randrange(2, 5))]
        gap = rng.choice(((0, 0), (0, 1), (0, 4), (1, 3), (2, 4), (4, 5)))
        weights = dict(zip(alpha, rng.sample(["0.3", "1.0000000005", "1", "2.5", "4", "9"], len(alpha))))
        yield f"random_{i:02d}", sequences, gap, rng.choice((1, 2, 5, 100)), weights
    name_list = ("baby", "BIBLE_16", "Leviathan_16", "Kosarak10k_16", "SIGN_16", "Yoochoose_16",
                 "syn_4000x40_s42", "syn_250x640_s42")
    for name in name_list:
        ds = manifest[name]
        rows = (DATA / ds["file"]).read_text(encoding="ascii").splitlines()
        for i in range(4):
            chunks = []
            for s in rng.sample(rows, 4):
                start = rng.randrange(max(0, len(s) - 8) + 1)
                chunks.append(s[start:start+8])
            for gap in ((0, 0), (0, 3), (1, 5)):
                yield f"slice_{name}_{i}_{gap[0]}_{gap[1]}", chunks, gap, 20, ds["weights"]


def numeric_probes(test_file):
    records = []
    for label, seq, weights in (
        ("safe_near_midpoint", "aab", {"a": "1.0000000005", "b": "0.3"}),
        ("whole_output_over_u64", "aa", {"a": "10000000000000000000"}),
        ("accepted_max_scale_and_large_weight", "ab", {"a": "18000000000000000000", "b": "0.000000000001"}),
    ):
        test_file.write_text(seq + "\n", encoding="ascii")
        variants = {}
        expected = oracle([seq], (0, 0), 2, weights)[0]
        for bound in ("wmax", "h"):
            result, error = cli(test_file, (0, 0), 2, weights, "dfom_full", bound)
            variants[bound] = {"actual": result, "error": error, "match": result == expected}
        records.append(dict(probe=label, sequence_length=len(seq), weights=weights, expected=expected, results=variants))
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probes-only", action="store_true")
    args = parser.parse_args()
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    fixture_dir = OUT / "scratch"
    fixture_dir.mkdir(exist_ok=True)
    test_file = fixture_dir / "flow-input.txt"
    report = dict(seed=SEED, cases=[], checks={}, numeric_probes=[])
    checks = Counter()
    if not args.probes_only:
        for name, sequences, gap, k, weights in workloads(manifest):
            test_file.write_text("\n".join(sequences) + "\n", encoding="ascii")
            answer, supports, exact_weights, scores = oracle(sequences, gap, k, weights)
            checks.update(audit_bounds(sequences, gap, supports, exact_weights, scores))
            mismatches = []
            # Full mode is the main subject. Verify other counters on selected families.
            modes = MODES if name.startswith(("slice_", "random_")) else ("dfom_full",)
            options = [(mode, bound, True) for mode in modes for bound in ("wmax", "h")]
            if name.startswith("slice_"):
                options.extend(("dfom_full", bound, False) for bound in ("wmax", "h"))
            for mode, bound, compress in options:
                actual, error = cli(test_file, gap, k, weights, mode, bound, compress)
                checks["cli_comparisons"] += 1
                if actual != answer:
                    mismatches.append(dict(mode=mode, bound=bound, compress=compress, actual=actual, error=error))
            report["cases"].append(dict(
                name=name, sequences=sequences, gap=gap, k=k, weights=weights,
                candidate_count=len(supports), expected_count=len(answer), signature=signature(answer),
                expected=answer if mismatches else answer[:3], mismatches=mismatches,
            ))
            if mismatches:
                checks["failed_cases"] += 1
            checks["workloads"] += 1
    report["checks"] = dict(checks)
    report["numeric_probes"] = numeric_probes(test_file)
    target = LOG / ("numeric-probes.json" if args.probes_only else "flow-verification.json")
    dump(target, report)
    print(report["checks"])
    for row in report["numeric_probes"]:
        print(row["probe"], [(key, value["match"]) for key, value in row["results"].items()])
    return bool(checks["failed_cases"])


if __name__ == "__main__":
    raise SystemExit(main())

