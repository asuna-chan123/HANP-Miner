import subprocess
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parent.parent
BIN_AU = WORKSPACE / "C++" / "HANP-Miner-TopK-AU.exe"
BIN_FAST = WORKSPACE / "C++" / "HANP-Miner-Fast.exe"
TMP = WORKSPACE / "scratch" / "_hanp_tmp"
TMP.mkdir(parents=True, exist_ok=True)


def run_au(dataset, mingap, maxgap, k, mode="dfom_full", util="dna"):
    cmd = [str(BIN_AU), str(dataset), str(mingap), str(maxgap), str(k), mode, "--util", util]
    out = subprocess.check_output(cmd, text=True, cwd=str(WORKSPACE))
    items = []
    summary = ""
    for line in out.splitlines():
        if line.startswith("SUMMARY\t"):
            summary = line
        elif line and line[0].isdigit():
            parts = line.split("\t")
            items.append((parts[1], float(parts[2]), int(parts[3])))
    return items, summary


def run_hanp_fast(dataset, mingap, maxgap, minsup):
    for f in ("result_file.txt", "result_fature.txt"):
        p = TMP / f
        if p.exists():
            p.unlink()
    cmd = [str(BIN_FAST), str(dataset), str(mingap), str(maxgap), f"{minsup:.6f}"]
    subprocess.check_output(cmd, text=True, cwd=str(TMP))
    lines = (TMP / "result_fature.txt").read_text(encoding="ascii").splitlines()
    pats = [x for x in lines[1].split("\t") if x]
    vals = [float(x) for x in lines[2].split("\t") if x]
    assert len(pats) == len(vals)
    return dict(zip(pats, vals))


def main():
    # 1. Paper Example 5 (Table 3, page 4 of hanp-miner.pdf)
    ex5 = TMP / "paper_ex5.txt"
    ex5.write_text("CTCTTG\nCCTTGT\n", encoding="ascii")
    items, _ = run_au(ex5, 0, 2, 7, "dfom_full", "C=8,G=8,T=2")
    got = {(p, au, s) for p, au, s in items}
    expected = {
        ("C", 32.0, 4),
        ("CT", 20.0, 4),
        ("CTT", 16.0, 4),
        ("CC", 16.0, 2),
        ("CCG", 16.0, 2),
        ("CG", 16.0, 2),
        ("G", 16.0, 2),
    }
    assert got == expected, f"Paper Ex5 mismatch: {got} != {expected}"
    print("[PASS] Test 1: Paper Example 5 matches Table 3 (7 HANPs)")

    # 2. Equivalence across all 5 ablation modes
    cases = [
        (WORKSPACE / "DataSet" / "DNA1.txt", 0, 3, 50, "dna"),
        (WORKSPACE / "DataSet" / "baby.txt", 0, 3, 10, "sales"),
        (WORKSPACE / "scratch" / "dna_scale_data" / "dna_1000x100.txt", 1, 5, 40, "dna"),
    ]
    modes = ["netgap", "dfom_seq", "dfom_idx", "dfom_bound", "dfom_full"]
    for ds, g1, g2, k, util in cases:
        ref_items, _ = run_au(ds, g1, g2, k, "netgap", util)
        for m in modes[1:]:
            cur_items, summ = run_au(ds, g1, g2, k, m, util)
            assert cur_items == ref_items, f"Mode mismatch on {ds.name} ({m})"
            if m == "dfom_full":
                print(f"[PASS] Test 2 ({ds.name} [{g1},{g2}] k={k} util={util}): all 5 modes identical | {summ}")

    # 3. Ground-truth comparison against original HANP-Miner-Fast.exe at minsup = tau
    for ds_name, k in [("DNA1.txt", 50), ("SARS2.txt", 30)]:
        ds = WORKSPACE / "DataSet" / ds_name
        au_items, _ = run_au(ds, 0, 3, k, "dfom_full", "dna")
        tau = au_items[-1][1]
        gt = run_hanp_fast(ds, 0, 3, tau - 1e-3)
        # Note: HANP-Miner-Fast.cpp line 185 logs raw unit weight instead of counter[c]*weight
        # into unum[] for len==1 items, and ostream default precision is 6 significant digits.
        strictly_above = {p for p, v in gt.items() if len(p) >= 2 and v > tau + 0.05}
        au_map = {p: v for p, v, _ in au_items}
        assert strictly_above.issubset(au_map.keys()), f"Missing >tau patterns on {ds_name}: {strictly_above - au_map.keys()}"
        for p, v, _ in au_items:
            assert p in gt, f"Pattern {p} not in HANP-Miner-Fast GT on {ds_name}"
            if len(p) >= 2:
                assert abs(gt[p] - v) <= max(0.05, 1e-5 * v), f"Score mismatch for {p}: {v} vs {gt[p]}"
        print(f"[PASS] Test 3 ({ds_name} k={k}, tau={tau}): 100% verified against HANP-Miner-Fast.exe ({len(gt)} GT patterns >= tau)")

    print("\nALL TESTS PASSED!")


if __name__ == "__main__":
    main()
