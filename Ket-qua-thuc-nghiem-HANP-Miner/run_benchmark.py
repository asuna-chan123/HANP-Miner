"""Reproduction harness for the HANP-Miner PAU experiments on Windows."""
import argparse
from collections import Counter
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from random import Random
import re
from statistics import median
import subprocess
from time import perf_counter

OUT = Path(__file__).resolve().parent
REPO = OUT.parent / "Pattern-Mining" / "HANP-Miner"
DATA = OUT / "data"
LOG = OUT / "logs"
BUILD = OUT / "build"
BIN = BUILD / "hanp-topk.exe"
SOURCE = BUILD / "HANP-Miner-TopK-AU.cpp"
COMPILER = os.environ.get("CXX", "g++")
TIMEOUT = 180
RAM_LIMIT = 4096
SEED = 20270101
SYN_WEIGHTS = dict(zip("abcdefgh", ("0.5", "1", "1.5", "2", "3", "4", "6", "10")))
SALES_WEIGHTS = dict(zip("abcdef", ("1", "2", "0.3", "1", "5", "2")))
GAPS = ((0, 0), (0, 3), (1, 5))
KS = (10, 50, 100)
VARIANTS = {"wmax": ("dfom_full", "wmax", True), "h": ("dfom_full", "h", True)}
METRICS = (
    "total_ms", "wall_ms", "peak_ram_mb", "read_ms", "index_ms", "intersect_ms",
    "bound_ms", "filter_ms", "gen_ms", "cands", "pruned_filter", "pruned_global",
    "pruned_seq", "early_stops", "seq_calls", "pos_checks",
)


def dump(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(path)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def signature(items):
    return sha256(json.dumps(items, separators=(",", ":")).encode()).hexdigest()


def profile(rows):
    sizes = [len(row) for row in rows]
    counts = Counter("".join(rows))
    return dict(
        num_sequences=len(rows), positions=sum(sizes), mean_length=round(sum(sizes) / len(sizes), 4),
        min_length=min(sizes), max_length=max(sizes), alphabet="".join(sorted(counts)),
        histogram=dict(sorted(counts.items())), max_symbol_share=round(max(counts.values()) / sum(sizes), 6),
    )


def export_data(name, rows, weights, provenance):
    target = DATA / f"{name}.txt"
    target.write_bytes(("\n".join(rows) + "\n").encode("ascii"))
    return dict(file=target.name, sha256=digest(target), weights=weights, **profile(rows), **provenance)


def prepare():
    manifest = {}
    source = REPO / "DataSet" / "baby.txt"
    manifest["baby"] = export_data(
        "baby", source.read_text(encoding="ascii").splitlines(), SALES_WEIGHTS,
        dict(kind="real_native", source=str(source.relative_to(REPO)), source_sha256=digest(source)),
    )
    for n, length in [(250, 40), (1000, 40), (4000, 40), (16000, 40),
                      (250, 160), (250, 320), (250, 640)]:
        seeds = (42, 73, 101) if (n, length) in ((4000, 40), (250, 640)) else (42,)
        for seed in seeds:
            label = f"syn_{n}x{length}_s{seed}"
            rng = Random(seed)
            rows = ["".join(rng.choices("abcdefgh", k=length)) for _ in range(n)]
            manifest[label] = export_data(
                label, rows, SYN_WEIGHTS, dict(kind="synthetic", seed=seed, distribution="uniform 1/8"),
            )
    for label, probabilities in {
        "rep_medium": [0.25] * 2 + [1 / 12] * 6,
        "rep_high": [0.35] * 2 + [0.05] * 6,
    }.items():
        rng = Random(42)
        rows = ["".join(rng.choices("abcdefgh", weights=probabilities, k=40)) for _ in range(1000)]
        manifest[label] = export_data(
            label, rows, SYN_WEIGHTS, dict(kind="synthetic", seed=42, distribution=probabilities),
        )

    # Preserve the order and number of positions in every retained input row.
    token = re.compile(r"^(\d+)\[\d+(?:\.\d+)?\]$")
    encoded_weights = dict(zip("abcdefghijklmnop", (
        "1", "2", "3", "4", "5", "6", "8", "10", "0.5", "1", "1.5", "2", "2.5", "3", "3.5", "4"
    )))
    for name, count in (("BIBLE", 900), ("Leviathan", 900), ("Kosarak10k", 1800),
                        ("SIGN", 600), ("Yoochoose", 1800)):
        src = REPO / "02_ChuanSPMF" / "goc" / f"{name}.txt"
        sequences = []
        total_rows = multievent = excluded_length = 0
        with src.open(encoding="utf-8-sig") as f:
            for line in f:
                if not line.strip():
                    continue
                items = []
                itemset_size = 0
                row_has_itemset = False
                for field in line.split():
                    if field == "-2":
                        break
                    if field == "-1":
                        row_has_itemset = row_has_itemset or itemset_size > 1
                        itemset_size = 0
                        continue
                    match = token.fullmatch(field)
                    if not match:
                        raise ValueError(f"{src}: unexpected token {field!r}")
                    items.append(int(match[1]))
                    itemset_size += 1
                total_rows += 1
                if row_has_itemset:
                    multievent += 1
                if 1 <= len(items) <= 128:
                    sequences.append(items)
                else:
                    excluded_length += 1
        rng = Random(SEED)
        selected_indices = sorted(rng.sample(range(len(sequences)), min(count, len(sequences))))
        selected = [sequences[i] for i in selected_indices]
        ids = Counter(item for row in selected for item in row)
        top = sorted(ids, key=lambda item: (-ids[item], item))[:8]
        major = dict(zip(top, "abcdefgh"))
        def encode(item):
            if item in major:
                return major[item]
            return "ijklmnop"[int.from_bytes(sha256(str(item).encode("ascii")).digest()[:8], "big") % 8]
        rows = ["".join(map(encode, row)) for row in selected]
        label = f"{name}_16"
        manifest[label] = export_data(
            label, rows, encoded_weights, dict(
                kind="real_encoded", source=str(src.relative_to(REPO)), source_sha256=digest(src),
                seed=SEED, source_rows=total_rows, eligible_rows=len(sequences),
                excluded_length=excluded_length, source_rows_with_itemsets=multievent,
                source_item_ids_in_sample=len(ids), sampled_eligible_indices_zero_based=selected_indices,
                top_item_to_symbol=major, tail="SHA256 decimal item ID, first 8 bytes big endian modulo 8",
                itemsets="linearized in stored token order; original utilities discarded",
            ),
        )
    dump(DATA / "manifest.json", manifest)
    return manifest


def checked_patterns(payload):
    rows = []
    for row in payload["patterns"]:
        au = Decimal(row["au"])
        assert au == au.quantize(Decimal("0.000000001")), row
        assert row["support"] > 0, row
        rows.append((row["motif"], format(au, ".9f"), row["support"]))
    assert payload["summary"]["returned"] == len(rows), payload["summary"]
    assert len({r[0] for r in rows}) == len(rows), rows
    assert sorted(rows, key=lambda r: (-Decimal(r[1]), -r[2], r[0])) == rows, rows
    return rows


def invoke(dataset, gap, k, variant, *, util=None, detail=False):
    mode, bound, compress = variant
    util = util or dataset["weights"]
    text = ",".join(f"{c}={w}" for c, w in util.items())
    cmd = [str(BIN), str(DATA / dataset["file"]), str(gap[0]), str(gap[1]), str(k),
           mode, "--util", text, "--bound", bound, "--json"]
    if not compress:
        cmd.append("--no-compress")
    if detail:
        cmd.extend(("--detail-timers", "--bound-stats"))
    begin = perf_counter()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return dict(status="timeout", wall_ms=round((perf_counter() - begin) * 1000, 3)), None
    wall_ms = round((perf_counter() - begin) * 1000, 3)
    if proc.returncode != 0:
        return dict(status="error", wall_ms=wall_ms, returncode=proc.returncode, stderr=proc.stderr[-2000:]), None
    try:
        parsed = json.loads(proc.stdout, parse_float=Decimal)
        patterns = checked_patterns(parsed)
        if len(patterns) > k:
            raise ValueError("more than k patterns")
        result = {key: float(value) if isinstance(value, Decimal) else value
                  for key, value in parsed["summary"].items()}
    except (KeyError, AssertionError, ValueError, ArithmeticError) as err:
        return dict(status="invalid_result", wall_ms=wall_ms, error=str(err)[:2000]), None
    result["wall_ms"] = wall_ms
    result["status"] = "over_ram" if result["peak_ram_mb"] > RAM_LIMIT else "ok"
    result["signature"] = signature(patterns)
    return result, patterns


@dataclass
class Case:
    group: str
    name: str
    gap: tuple
    k: int
    variants: dict
    label: str = ""
    weights: dict | None = None
    diagnostics: bool = False

    @property
    def key(self):
        text = f"{self.group}-{self.name}-{self.gap[0]}_{self.gap[1]}-{self.k}"
        return text + (f"-{self.label}" if self.label else "")


def groups():
    cores = ("baby", "syn_4000x40_s42", "syn_250x640_s42")
    real_extra = ("BIBLE_16", "Leviathan_16", "Kosarak10k_16", "SIGN_16", "Yoochoose_16")
    datasets = (*cores, *real_extra)
    # Finish at least one condition on every dataset before moving to heavier settings.
    for gap, k in ((g, k) for k in KS for g in GAPS):
        for data in datasets:
            yield Case("main", data, gap, k, VARIANTS, diagnostics=(k == 50 and gap == (0, 3)))
    for axis, names in (
        ("nseq", ("syn_250x40_s42", "syn_1000x40_s42", "syn_4000x40_s42", "syn_16000x40_s42")),
        ("length", ("syn_250x40_s42", "syn_250x160_s42", "syn_250x320_s42", "syn_250x640_s42")),
    ):
        for name in names:
            yield Case("scale", name, (0, 3), 50, VARIANTS, label=axis)
    for name in (*cores, "Kosarak10k_16"):
        gap, k = ((0, 0), 50) if name == "baby" else ((0, 3), 50)
        for bound in ("wmax", "h"):
            variants = {mode: (mode, bound, True) for mode in ("dfom_seq", "dfom_idx", "dfom_bound", "dfom_full")}
            yield Case("ablation", name, gap, k, variants, label=bound)
    for name in ("baby", "syn_4000x40_s42", "syn_250x640_s42", "syn_16000x40_s42", "Kosarak10k_16"):
        gap, k = ((0, 0), 50) if name == "baby" else ((0, 3), 50)
        for bound in ("wmax", "h"):
            yield Case("compression", name, gap, k,
                       {"on": ("dfom_full", bound, True), "off": ("dfom_full", bound, False)}, label=bound)
    for name in ("syn_1000x40_s42", "rep_medium", "rep_high"):
        yield Case("repetition", name, (0, 3), 50, VARIANTS)
    for label, values in (
        ("uniform", ("2",) * 8), ("mild_4_5", ("1", "1.5", "2", "2.5", "3", "3.5", "4", "4.5")),
        ("skew_20", tuple(SYN_WEIGHTS.values())),
        ("extreme_100", ("0.2", "0.4", "0.6", "0.8", "1", "1.5", "2", "20")),
    ):
        yield Case("weights", "syn_1000x40_s42", (0, 3), 50, VARIANTS, label=label,
                   weights=dict(zip("abcdefgh", values)), diagnostics=True)
    for name in ("syn_4000x40", "syn_250x640"):
        for seed in (42, 73, 101):
            for gap, k in (((0, 3), 50), ((1, 5), 100)):
                yield Case("seeds", f"{name}_s{seed}", gap, k, VARIANTS, label=str(seed))


def quartile_span(values):
    data = sorted(values)
    half = len(data) // 2
    return median(data[-half:]) - median(data[:half]) if half else 0


def describe(records):
    ok = [r for r in records if r["status"] == "ok"]
    return dict(
        attempts=len(records), ok=len(ok), statuses=dict(Counter(r["status"] for r in records)),
        median={key: median(r[key] for r in ok) for key in METRICS if ok and key in ok[0]},
        iqr={key: quartile_span([r[key] for r in ok]) for key in ("total_ms", "wall_ms", "peak_ram_mb") if ok},
    )


def run_cases(manifest, repeats, scope):
    raw_file = LOG / "runs.jsonl"
    sum_file = LOG / "cases.jsonl"
    prior = {}
    if sum_file.exists():
        for line in sum_file.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            prior[row["id"]] = row
    measured = {}
    # Exact repetitions of the same pair can reuse the distribution in another group.
    for r in prior.values():
        if r["all_match"] and (r["group"] == "main" or r["group"] == "scale"):
            measured[(r["dataset"], tuple(r["gap"]), r["k"])] = r

    cases = list(groups())
    if scope == "core":
        cases = [c for c in cases if c.group == "main"]
    if scope == "secondary":
        cases = [c for c in cases if c.group != "main"]
    with raw_file.open("a", encoding="utf-8") as raw, sum_file.open("a", encoding="utf-8") as summary:
        for case in cases:
            if case.key in prior:
                continue
            start = perf_counter()
            dataset = manifest[case.name]
            desc = dict(id=case.key, group=case.group, dataset=case.name, gap=case.gap, k=case.k,
                        label=case.label, weights=case.weights or dataset["weights"], variants=case.variants,
                        H=1 + (dataset["max_length"] - 1) // (case.gap[0] + 1))
            measured_key = (case.name, case.gap, case.k)
            if case.group in ("scale", "seeds") and measured_key in measured:
                reused = measured[measured_key]
                row = dict(reused, **desc, reused_from=reused.get("reused_from", reused["id"]))
            else:
                attempts = {label: [] for label in case.variants}
                top = {}
                sigs = set()
                diag = {}
                armed = list(case.variants)
                for trial in range(repeats + 1):
                    order = armed[trial % len(armed):] + armed[:trial % len(armed)] if armed else []
                    for label in order:
                        got, pats = invoke(dataset, case.gap, case.k, case.variants[label], util=case.weights)
                        entry = dict(id=case.key, group=case.group, dataset=case.name, gap=case.gap, k=case.k,
                                     variant=label, trial=trial, role="warmup" if trial == 0 else "measurement", **got)
                        raw.write(json.dumps(entry, ensure_ascii=False) + "\n")
                        raw.flush()
                        if trial > 0:
                            attempts[label].append(got)
                        if got["status"] == "ok":
                            sigs.add(got["signature"])
                            if label not in top:
                                top[label] = pats
                            elif top[label] != pats:
                                dump(LOG / f"mismatch-{case.key}-{label}-{trial}.json", {"first": top[label], "actual": pats})
                        elif got["status"] in ("timeout", "over_ram", "error", "invalid_result"):
                            armed.remove(label)
                if case.diagnostics:
                    for label in armed:
                        got, pats = invoke(dataset, case.gap, case.k, case.variants[label], util=case.weights, detail=True)
                        diag[label] = got
                        if got["status"] == "ok":
                            sigs.add(got["signature"])
                reductions = {}
                aggregates = {label: describe(runs) for label, runs in attempts.items()}
                if len(case.variants) == 2:
                    before, after = case.variants
                    a, b = (aggregates[label]["median"] for label in (before, after))
                    if a and b:
                        reductions = dict(
                            speedup=a["total_ms"] / b["total_ms"] if b["total_ms"] else None,
                            wall_speedup=a["wall_ms"] / b["wall_ms"] if b["wall_ms"] else None,
                            seq_calls_reduction_pct=100 * (1 - b["seq_calls"] / a["seq_calls"]) if a["seq_calls"] else None,
                            cands_reduction_pct=100 * (1 - b["cands"] / a["cands"]) if a["cands"] else None,
                            pos_checks_reduction_pct=100 * (1 - b["pos_checks"] / a["pos_checks"]) if a["pos_checks"] else None,
                            peak_ram_delta_mib=b["peak_ram_mb"] - a["peak_ram_mb"],
                        )
                row = dict(desc, all_match=len(sigs) == 1 and len(top) == len(case.variants),
                           complete=all(a["ok"] == repeats for a in aggregates.values()),
                           signatures=sorted(sigs), summary=aggregates,
                           reductions=reductions, diagnostics=diag,
                           top=top, elapsed_s=round(perf_counter() - start, 3))
                if case.group in ("main", "scale") and row["all_match"] and row["complete"]:
                    measured[measured_key] = row
            summary.write(json.dumps(row, ensure_ascii=False) + "\n")
            summary.flush()
            temps = " ".join(f"{name}:{desc['median'].get('total_ms', '-')}ms" for name, desc in row["summary"].items())
            print(f"{case.key} complete={row['complete']} equal={row['all_match']} {temps}", flush=True)


def export_summary():
    path = LOG / "cases.jsonl"
    if not path.exists():
        return
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    with (OUT / "bang-ket-qua.csv").open("w", encoding="utf-8-sig", newline="") as f:
        fields = ("case", "group", "dataset", "min_gap", "max_gap", "k", "H", "variant",
                  "complete", "signature_match", "ok", "attempts", "statuses",
                  "total_iqr_ms", "wall_iqr_ms", "ram_iqr_mib", "reuse", *METRICS)
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for r in rows:
            for label, a in r["summary"].items():
                writer.writerow(dict(
                    case=r["id"], group=r["group"], dataset=r["dataset"], min_gap=r["gap"][0],
                    max_gap=r["gap"][1], k=r["k"], H=r["H"], variant=label, complete=r["complete"],
                    signature_match=r["all_match"], ok=a["ok"], attempts=a["attempts"],
                    statuses=json.dumps(a["statuses"]), total_iqr_ms=a["iqr"].get("total_ms"),
                    wall_iqr_ms=a["iqr"].get("wall_ms"), ram_iqr_mib=a["iqr"].get("peak_ram_mb"),
                    reuse=r.get("reused_from"), **a["median"],
                ))
    comparative = [row for row in rows if row["group"] == "main"]
    measurements = ("total_ms", "wall_ms", "peak_ram_mb", "cands", "seq_calls", "pos_checks")
    ratio_fields = ("speedup", "wall_speedup", "seq_calls_reduction_pct", "cands_reduction_pct",
                    "pos_checks_reduction_pct", "peak_ram_delta_mib")
    with (OUT / "so-sanh-h-wmax.csv").open("w", encoding="utf-8-sig", newline="") as f:
        fields = ["dataset", "min_gap", "max_gap", "k", "H", "complete", "signature_match"]
        for label in ("wmax", "h"):
            fields.extend(f"{label}_{name}" for name in (*measurements, "total_iqr_ms"))
        writer = csv.DictWriter(f, fieldnames=fields + list(ratio_fields))
        writer.writeheader()
        for r in comparative:
            record = dict(dataset=r["dataset"], min_gap=r["gap"][0], max_gap=r["gap"][1],
                          k=r["k"], H=r["H"], complete=r["complete"], signature_match=r["all_match"],
                          **r["reductions"])
            for label in ("wmax", "h"):
                stats = r["summary"][label]
                record.update((f"{label}_{name}", stats["median"].get(name)) for name in measurements)
                record[f"{label}_total_iqr_ms"] = stats["iqr"].get("total_ms")
            writer.writerow(record)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=("all", "core", "secondary"), default="all")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--export-only", action="store_true")
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    for p in (DATA, LOG, BUILD):
        p.mkdir(exist_ok=True)
    if args.export_only:
        export_summary()
        return
    manifest_path = DATA / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else prepare()
    if args.prepare_only:
        for key, value in manifest.items():
            print(key, value["num_sequences"], value["positions"], value["max_length"], value["alphabet"])
        return

    metadata_path = LOG / "metadata.json"
    meta = dict(
        utc_start=datetime.now(timezone.utc).isoformat(), platform=platform.platform(),
        cpu=os.environ.get("PROCESSOR_IDENTIFIER"), processor_count=os.cpu_count(),
        python=platform.python_version(),
        compiler=subprocess.check_output([COMPILER, "--version"], text=True).splitlines()[0],
        build_flags=["-std=c++17", "-O2", "-DNDEBUG", "-static", "-lpsapi"],
        source_sha256=digest(SOURCE), binary_sha256=digest(BIN), repeats=args.repeats, warmups=1,
        timeout_seconds=TIMEOUT, peak_working_set_flag_mib=RAM_LIMIT,
        measurement_notes="one fresh process per run, alternating/rotating execution order, no concurrent benchmark runs",
    )
    if metadata_path.exists():
        old = json.loads(metadata_path.read_text(encoding="utf-8"))
        for key in ("source_sha256", "binary_sha256", "repeats"):
            if meta[key] != old[key]:
                raise ValueError(f"Cannot append runs after changing {key}")
    else:
        dump(metadata_path, meta)
    run_cases(manifest, args.repeats, args.scope)
    export_summary()


if __name__ == "__main__":
    main()

