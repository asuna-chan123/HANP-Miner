"""Isolate one legacy support-counter boundary behavior on a disposable copy."""
import json
import os
import subprocess

from crosscheck_original import BUILD, FIXTURES, LOG, OUT, PORTABLE, WEIGHTS, digest, dump, oracle

before = b"j<=parent+sub_ptn[L-2].max+1;j++"
after = b"j<=parent+sub_ptn[L-2].max+1 && j<(int)strlen(S);j++"
raw = PORTABLE.read_bytes()
assert raw.count(before) == 1
source = BUILD / "HANP-Miner-original-clipped.cpp"
source.write_bytes(raw.replace(before, after))
binary = BUILD / "hanp-original-clipped.exe"
subprocess.run([os.environ.get("CXX", "g++"), "-std=c++17", "-O2", "-DNDEBUG", "-static",
                str(source), "-o", str(binary), "-lpsapi"], capture_output=True, check=True)
prior = json.loads((LOG / "original-crosscheck.json").read_text(encoding="utf-8"))
output = OUT / "scratch" / "legacy-gap-diagnostic"
output.mkdir(exist_ok=True, parents=True)
cases = []
for old in prior["cases"]:
    i = old["test"]
    seq, gap, k = FIXTURES[i - 1]
    fixture = output / f"case-{i}.txt"
    fixture.write_text("\n".join(seq) + "\n", encoding="ascii")
    cutoff = old["cutoff"]
    _, supports, _, scores = oracle(seq, gap, k, WEIGHTS)
    expected = {pat for pat, score in scores.items() if score >= cutoff}
    run = subprocess.run([str(binary), str(fixture), str(gap[0]), str(gap[1]), str(cutoff)],
                         cwd=output, capture_output=True, text=True, timeout=30, check=True)
    raw = run.stdout.split("The number of frequent patterns:", 1)[0].split()
    got = set(raw)
    cases.append(dict(test=i, gap=gap, cutoff=cutoff, original_match=old["original_match"],
                      clip_match=expected == got and len(raw) == len(got),
                      before_extra={p: {"exact_pau": str(scores.get(p, 0)), "exact_support": sum(supports.get(p, []))}
                                    for p in old["original_extra"]},
                      after_extra=sorted(got-expected), after_missing=sorted(expected-got)))
dump(LOG / "original-gap-diagnostic.json", dict(
    source_sha256=digest(source), change="exclude child indices j >= strlen(S)", cases=cases,
))
for row in cases:
    if not row["original_match"] or not row["clip_match"]:
        print(row)
print(sum(r["clip_match"] for r in cases), "/", len(cases), "clipped cases match")

