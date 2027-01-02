"""Threshold-only reference check using the locally supplied HANP-Miner implementation."""
import json
import os
import re
import subprocess
from decimal import Decimal, ROUND_FLOOR

from run_benchmark import REPO, OUT, BUILD, LOG, BIN, dump, digest
from verify_flow import format_score, oracle

WEIGHTS = {"a": "3", "c": "6", "g": "6", "t": "4"}
ORIGINAL = REPO / "C++" / "HANP-Miner.cpp"
PORTABLE = BUILD / "HANP-Miner-original-for-check.cpp"
REFERENCE = BUILD / "hanp-original.exe"

FIXTURES = [
    (["acgacg", "ctgact"], (0, 0), 4),
    (["acgacg", "ctgact"], (0, 3), 7),
    (["acgacg", "ctgact"], (1, 5), 10),
    (["aaaaaa", "ccca", "aggagt"], (0, 0), 6),
    (["aaaaaa", "ccca", "aggagt"], (0, 3), 6),
    (["tacgctac", "agtagcgt", "gggtca"], (0, 3), 10),
    (["tacgctac", "agtagcgt", "gggtca"], (1, 5), 15),
    (["ttt", "ccc", "aa", "aa", "gggg"], (0, 3), 5),
]


def main():
    old = ORIGINAL.read_bytes()
    edits = (
        (b"for (i=0;i<ptn_len+1;i++)", b"for (int i=0;i<ptn_len+1;i++)"),
        (b"for (i=0;i<strlen(S)-ptn_len;i++)", b"for (int i=0;i<strlen(S)-ptn_len;i++)"),
    )
    for before, after in edits:
        if old.count(before) != 1:
            raise ValueError(f"Original source no longer matches expected portability edit: {before!r}")
        old = old.replace(before, after)
    PORTABLE.write_bytes(old)
    compiler = os.environ.get("CXX", "g++")
    used = [compiler, "-std=c++17", "-O2", "-DNDEBUG", "-static", str(PORTABLE), "-o", str(REFERENCE), "-lpsapi"]
    build = subprocess.run(used, capture_output=True, text=True, errors="replace")
    if build.returncode:
        dump(LOG / "original-crosscheck.json", dict(compile_error=build.stderr, command=used))
        return 1

    reports = []
    tmp = OUT / "scratch" / "original-crosscheck"
    tmp.mkdir(parents=True, exist_ok=True)
    for i, (sequences, gap, k) in enumerate(FIXTURES, 1):
        test = tmp / f"case-{i}.txt"
        test.write_bytes(("\n".join(sequences) + "\n").encode("ascii"))
        topk, supports, _, scores = oracle(sequences, gap, k, WEIGHTS)
        assert topk
        cutoff = max(1, int(Decimal(topk[-1][1]).to_integral_value(rounding=ROUND_FLOOR)))
        expected = {p for p, au in scores.items() if au >= cutoff}
        a, b = map(str, gap)
        run_orig = subprocess.run([str(REFERENCE), str(test), a, b, str(cutoff)], cwd=tmp,
                                  capture_output=True, text=True, errors="replace", timeout=30)
        stdout_prefix = run_orig.stdout.split("The number of frequent patterns:", 1)[0]
        tokens = stdout_prefix.split()
        if any(re.fullmatch(r"[acgt]+", t) is None for t in tokens):
            raise ValueError(stdout_prefix)
        original_set = set(tokens)
        modern = subprocess.run(
            [str(BIN), str(test), a, b, str(k), "dfom_full", "--util", "a=3,c=6,g=6,t=4",
             "--bound", "h", "--minau", str(cutoff), "--json"], cwd=tmp, capture_output=True, text=True, timeout=30,
        )
        modern.check_returncode()
        modern_payload = json.loads(modern.stdout, parse_float=Decimal)
        modern_set = {r["motif"] for r in modern_payload["patterns"]}
        threshold_scores_match = all(
            r["motif"] in scores
            and Decimal(r["au"]) == Decimal(format_score(scores[r["motif"]]))
            and r["support"] == sum(supports[r["motif"]])
            for r in modern_payload["patterns"]
        )
        reports.append(dict(
            test=i, sequences=sequences, gap=gap, k=k, cutoff=cutoff,
            expected_patterns=len(expected), legacy_exit=run_orig.returncode,
            original_patterns=len(tokens),
            original_match=run_orig.returncode == 0 and len(tokens) == len(expected) and expected == original_set,
            modern_match=modern_set == expected and threshold_scores_match,
            original_missing=sorted(expected - original_set), original_extra=sorted(original_set - expected),
            modern_missing=sorted(expected - modern_set), modern_extra=sorted(modern_set - expected),
        ))
    dump(LOG / "original-crosscheck.json", dict(
        source_sha256=digest(ORIGINAL), portable_sha256=digest(PORTABLE), compile_warnings=build.stderr,
        changes=["declare i in the two loop initializers of create_nettree"],
        weight_table=WEIGHTS, cases=reports,
    ))
    print(f"Original matches {sum(r['original_match'] for r in reports)}/{len(reports)}")
    print(f"Modern threshold matches {sum(r['modern_match'] for r in reports)}/{len(reports)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

