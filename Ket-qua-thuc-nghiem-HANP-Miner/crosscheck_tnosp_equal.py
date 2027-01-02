"""Compare full-dataset Top-k outputs with TNOSP when all utilities equal one."""
import json
import re
from pathlib import Path
import subprocess

from run_benchmark import DATA, LOG, BUILD, VARIANTS, dump, invoke

DATASETS = ("baby", "syn_4000x40_s42", "syn_250x640_s42", "BIBLE_16", "Leviathan_16",
            "Kosarak10k_16", "SIGN_16", "Yoochoose_16")


def main():
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    binary = BUILD / "tnosp-lowram.exe"
    rows = []
    for name in DATASETS:
        dataset = manifest[name]
        weights = dict.fromkeys(dataset["alphabet"], "1")
        for gap, k in (((0, 0), 50), ((0, 3), 50), ((1, 5), 10)):
            proc = subprocess.run(
                [str(binary), str(DATA / dataset["file"]), str(gap[0]), str(gap[1]), str(k), "dfom_full"],
                capture_output=True, text=True, timeout=180,
            )
            reference = []
            for line in proc.stdout.splitlines():
                m = re.fullmatch(r"([0-9]+)\t([a-z]+)\t([0-9]+)", line.strip())
                if m:
                    assert int(m[1]) == len(reference) + 1
                    reference.append((m[2], int(m[3])))
            stats, result = invoke(dataset, gap, k, VARIANTS["h"], util=weights)
            actual = [(p, s) for p, _, s in (result or [])]
            equal = proc.returncode == 0 and stats["status"] == "ok" and actual == reference and bool(reference)
            rows.append(dict(dataset=name, gap=gap, k=k, match=equal, modern_status=stats["status"],
                             tnosp_exit=proc.returncode, reference=reference, actual=actual))
    dump(LOG / "tnosp-equal-weights.json", rows)
    print(f"{sum(x['match'] for x in rows)}/{len(rows)} full datasets/cases matched TNOSP at unit weight.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

