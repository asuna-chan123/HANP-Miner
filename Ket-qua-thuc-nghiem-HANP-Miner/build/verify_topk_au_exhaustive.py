"""Independent brute-force PAU oracle & exhaustive verification for HANP-Miner-TopK-AU."""

from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
from itertools import combinations, pairwise, product
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import json
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "C++" / "HANP-Miner-TopK-AU.cpp"
BIN_AU = ROOT / "C++" / "HANP-Miner-TopK-AU.exe"
BIN_TNOSP = ROOT / "C++" / "HANP-Miner-Fast-TNOSP-LowRAM.exe"
MODES = ("netgap", "dfom_seq", "dfom_idx", "dfom_bound", "dfom_full")
BOUNDS = ("wmax", "h")
SEED = 20270101

COUNTER_CHECK = r'''
#define main topk_au_cli_main
#include "SOURCE_PATH"
#undef main
#include <array>

using Positions = array<int, 4>;
using Masks = array<unsigned, 4>;

void list_matches(const string& sequence, const string& pattern, int depth, int previous,
                  Positions& positions, vector<Positions>& matches) {
    if (depth == (int)pattern.size()) {
        matches.push_back(positions);
        return;
    }
    for (int i = previous + 1; i < (int)sequence.size(); ++i) {
        if (sequence[i] != pattern[depth]) continue;
        if (depth && (i - previous - 1 < mingap || i - previous - 1 > maxgap)) continue;
        positions[depth] = i;
        list_matches(sequence, pattern, depth + 1, i, positions, matches);
    }
}

int max_compatible(const vector<Positions>& matches, size_t begin, int length,
                   const Masks& used) {
    int best = 0;
    for (size_t i = begin; i < matches.size(); ++i) {
        Masks next = used;
        bool compatible = true;
        for (int depth = 0; depth < length; ++depth) {
            unsigned bit = 1u << matches[i][depth];
            if (next[depth] & bit) {
                compatible = false;
                break;
            }
            next[depth] |= bit;
        }
        if (compatible) best = max(best, 1 + max_compatible(matches, i + 1, length, next));
    }
    return best;
}

string symbols(int bits, int length) {
    string result(length, 'a');
    for (int i = 0; i < length; ++i) {
        if (bits & (1 << i)) result[i] = 'b';
    }
    return result;
}

int main() {
    int checked = 0;
    int mismatches = 0;
    for (int n = 1; n <= 8; ++n) {
        for (int s = 0; s < (1 << n); ++s) {
            const string sequence = symbols(s, n);
            sDB = {sequence, "ab"};
            max_seq_len = max(n, 2);
            build_position_index();
            for (int m = 1; m <= min(n, 4); ++m) {
                for (int p = 0; p < (1 << m); ++p) {
                    const string pattern = symbols(p, m);
                    vector<int> ids;
                    for (unsigned char c : pattern) ids.push_back(char_to_id[c]);
                    for (mingap = 0; mingap <= 3; ++mingap) {
                        for (maxgap = mingap; maxgap <= 3; ++maxgap) {
                            Positions positions{};
                            vector<Positions> matches;
                            list_matches(sequence, pattern, 0, -1, positions, matches);
                            const int exact = max_compatible(matches, 0, m, Masks{});
                            const int net = count_netgap_seq(sequence, pattern);
                            const int seq = count_dfom_seq(sequence, pattern);
                            const int idx = count_dfom_indexed(0, ids.data(), m);
                            if (net != exact || seq != exact || idx != exact) {
                                if (mismatches < 8) {
                                    cout << sequence << ' ' << pattern << ' ' << mingap << ' '
                                         << maxgap << " exact=" << exact << " netgap=" << net
                                         << " sequential=" << seq << " indexed=" << idx << '\n';
                                }
                                ++mismatches;
                            }
                            ++checked;
                        }
                    }
                }
            }
        }
    }
    cout << "COUNTERS " << checked << ' ' << mismatches << '\n';
    return mismatches ? 1 : 0;
}
'''


def round_half_up_9(frac: Fraction) -> str:
    """Exact 9-decimal rounding with half rounded up for positive Fraction."""
    scaled = frac * 1_000_000_000
    n, d = scaled.numerator, scaled.denominator
    q = (2 * n + d) // (2 * d)
    whole, dec = divmod(q, 1_000_000_000)
    return f"{whole}.{dec:09d}"


def maximum_compatible(matches: list[tuple[int, ...]]) -> int:
    by_root = defaultdict(list)
    for match in matches:
        by_root[match[0]].append(tuple(1 << p for p in match[1:]))
    groups = tuple(by_root.values())

    @lru_cache(maxsize=None)
    def pack(root: int, used: tuple[int, ...]) -> int:
        if root == len(groups):
            return 0
        largest = pack(root + 1, used)
        for occurrence in groups[root]:
            if all(not (a & b) for a, b in zip(used, occurrence)):
                next_used = tuple(a | b for a, b in zip(used, occurrence))
                largest = max(largest, 1 + pack(root + 1, next_used))
        return largest

    return pack(0, (0,) * (len(matches[0]) - 1))


def exact_topk_pau(
    sequences: list[str],
    gap: tuple[int, int],
    k: int,
    weights: dict[str, str],
) -> list[tuple[str, str, int]]:
    if not sequences:
        return []
    w_frac = {ch: Fraction(Decimal(val)) for ch, val in weights.items()}
    total_supp: dict[str, int] = defaultdict(int)
    for seq in sequences:
        matches: dict[str, list[tuple[int, ...]]] = defaultdict(list)
        for length in range(1, len(seq) + 1):
            for positions in combinations(range(len(seq)), length):
                if all(gap[0] <= b - a - 1 <= gap[1] for a, b in pairwise(positions)):
                    pat = "".join(seq[p] for p in positions)
                    matches[pat].append(positions)
        for pat, occs in matches.items():
            total_supp[pat] += maximum_compatible(occs)

    scored = []
    for pat, sup in total_supp.items():
        if sup <= 0:
            continue
        w_sum = sum(w_frac[c] for c in pat)
        pau_frac = Fraction(sup) * w_sum / len(pat)
        pau_str = round_half_up_9(pau_frac)
        pau_int = int(pau_str.replace(".", ""))
        scored.append((pat, pau_str, sup, pau_int))

    scored.sort(key=lambda item: (-item[3], -item[2], item[0]))
    return [(pat, pau_str, sup) for pat, pau_str, sup, _ in scored[:k]]


def format_util_arg(weights: dict[str, str]) -> str:
    return ",".join(f"{k}={v}" for k, v in weights.items())


def run_cpp_json(
    binary: Path,
    db_path: Path,
    gap: tuple[int, int],
    k: int,
    mode: str,
    bound: str,
    util_arg: str,
    compress: bool = True,
) -> tuple[list[tuple[str, str, int]], dict]:
    cmd = [
        str(binary),
        str(db_path),
        str(gap[0]),
        str(gap[1]),
        str(k),
        mode,
        "--bound",
        bound,
        "--util",
        util_arg,
        "--json",
    ]
    if not compress:
        cmd.append("--no-compress")
    proc = subprocess.run(cmd, capture_output=True, check=True, text=True, timeout=60)
    data = json.loads(proc.stdout)
    items = [
        (p["motif"], f"{Decimal(str(p['au'])):.9f}", int(p["support"]))
        for p in data["patterns"]
    ]
    # Re-extract exact string formatting from raw JSON text for "au" so no float loss
    raw_lines = proc.stdout.splitlines()
    exact_items = []
    for p in data["patterns"]:
        exact_items.append((p["motif"], p["au"], int(p["support"])))
    # Notice json.loads turns unquoted numbers into float; format from raw text via regex or string
    # Wait: in C++ json output, "au" is numeric. Let's format with Decimal(str(...)) or extract raw.
    import re
    au_matches = re.findall(r'"motif":\s*"([^"]*)",\s*"au":\s*([0-9]+\.[0-9]+)', proc.stdout)
    if len(au_matches) == len(data["patterns"]):
        exact_items = [
            (m, au_s, int(p["support"]))
            for (m, au_s), p in zip(au_matches, data["patterns"])
        ]
    return exact_items, data["summary"]


def write_db(path: Path, sequences: list[str]) -> Path:
    path.write_text("".join(s + "\n" for s in sequences), encoding="ascii")
    return path


def build_test_cases() -> list[dict]:
    cases = [
        {
            "name": "paper_example_5",
            "sequences": ["CTCTTG", "CCTTGT"],
            "gap": (0, 2),
            "k": 7,
            "weights": {"C": "8", "G": "8", "T": "2"},
        },
        {
            "name": "empty_db",
            "sequences": [],
            "gap": (0, 3),
            "k": 10,
            "weights": {"a": "3", "c": "6", "g": "6", "t": "4"},
        },
        {
            "name": "fewer_than_k",
            "sequences": ["z"],
            "gap": (0, 0),
            "k": 100,
            "weights": {"z": "1.5"},
        },
        {
            "name": "fewer_than_k_two_chars",
            "sequences": ["ab"],
            "gap": (0, 0),
            "k": 10,
            "weights": {"a": "1", "b": "2"},
        },
        {
            "name": "repeated_AAA_gap00",
            "sequences": ["AAA"],
            "gap": (0, 0),
            "k": 10,
            "weights": {"A": "1"},
        },
        {
            "name": "tie_support_ABB",
            "sequences": ["ABB"],
            "gap": (0, 0),
            "k": 1,
            "weights": {"A": "2", "B": "1"},
        },
        {
            "name": "tie_lex_BA",
            "sequences": ["BA"],
            "gap": (0, 0),
            "k": 1,
            "weights": {"A": "1", "B": "1"},
        },
        {
            "name": "branch_keep_ABABCC",
            "sequences": ["ABABCC"],
            "gap": (0, 0),
            "k": 2,
            "weights": {"A": "2", "B": "8", "C": "3"},
        },
        {
            "name": "midpoint_round_half_up_exact",
            "sequences": ["ABC"],
            "gap": (0, 0),
            "k": 4,
            "weights": {"A": "1.000000001", "B": "1", "C": "1.000000001"},
            # AB has W=2.000000001, len=2, sup=1 -> PAU = 1.0000000005 -> rounds UP to 1.000000001
            # BC has W=2.000000001, len=2, sup=1 -> PAU = 1.0000000005 -> rounds UP to 1.000000001
            # ABC has PAU = 1.000000000666... -> 1.000000001
            # A, AB, ABC, BC, C all tie at 1.000000001 and sup=1 -> lex order: A, AB, ABC, BC!
        },
        {
            "name": "decimal_0_3_precision",
            "sequences": ["ccc", "aaa", "bbb"],
            "gap": (0, 0),
            "k": 5,
            "weights": {"a": "0.3", "b": "0.3", "c": "0.3"},
        },
        {
            "name": "m_equals_H_boundary",
            "sequences": ["abab", "baba"],
            "gap": (1, 1),  # max_len=4, gmin=1 -> H = 1 + (4-1)//2 = 2
            "k": 5,
            "weights": {"a": "1", "b": "5"},
        },
        {
            "name": "U_equals_0_disjoint_seqs",
            "sequences": ["abab", "bcbc"],
            "gap": (0, 0),
            "k": 50,
            "weights": {"a": "1", "b": "2", "c": "0.3"},
        },
        {
            "name": "gap_boundaries_1_5",
            "sequences": ["abcabca", "bcaacb"],
            "gap": (1, 5),
            "k": 20,
            "weights": {"a": "1", "b": "2", "c": "0.3"},
        },
        {
            "name": "all_equal_weights_tnosp_equiv",
            "sequences": ["abacaba", "bcbabca", "aabcb"],
            "gap": (0, 2),
            "k": 6,
            "weights": {"a": "1", "b": "1", "c": "1"},
        },
    ]

    # Exhaustive binary strings up to length 6 (grouped in small DBs so every single string of len 1..6 is covered)
    all_bin = ["".join(bits) for L in range(1, 7) for bits in product("ab", repeat=L)]
    # Test individual interesting binary strings + batched chunks of all 126 binary strings
    for idx in range(0, len(all_bin), 6):
        chunk = all_bin[idx : idx + 6]
        cases.append({
            "name": f"binary_len1_6_chunk_{idx // 6:02d}",
            "sequences": chunk,
            "gap": ((idx // 6) % 2, 1 + ((idx // 6) % 3)),
            "k": 5 if (idx // 6) % 2 == 0 else 12,
            "weights": {"a": "1.2", "b": "4.7"},
        })

    # Also test single-sequence binary length 6 exhaustively for a representative subset + random pairs
    rng = Random(SEED)
    for idx in range(40):
        n_seqs = rng.randint(1, 6)
        seqs = [
            "".join(rng.choice("abcd") for _ in range(rng.randint(1, 8)))
            for _ in range(n_seqs)
        ]
        lo = rng.randint(0, 2)
        hi = rng.randint(lo, 5)
        weights = {
            "a": rng.choice(["0.3", "1", "1.25", "2.5"]),
            "b": rng.choice(["2", "5.5", "8", "0.75"]),
            "c": rng.choice(["0.5", "3", "6", "1.000000001"]),
            "d": rng.choice(["1", "4", "9.9", "0.1"]),
        }
        cases.append({
            "name": f"seeded_multi_{idx:02d}",
            "sequences": seqs,
            "gap": (lo, hi),
            "k": rng.choice([1, 2, 3, 5, 10, 50]),
            "weights": weights,
        })

    return cases


def main() -> int:
    compiler = os.environ.get("CXX", "g++")
    flags = ["-std=c++17", "-O2", "-DNDEBUG", "-static"]

    print("[1/3] Running exhaustive counter oracle (netgap / dfom_seq / dfom_idx)...", flush=True)
    with TemporaryDirectory(prefix="hanp-verify-") as tmp:
        tmp_dir = Path(tmp)
        counter_src = tmp_dir / "counter_check.cpp"
        counter_exe = tmp_dir / "counter_check.exe"
        counter_src.write_text(
            COUNTER_CHECK.replace("SOURCE_PATH", SOURCE.as_posix()),
            encoding="utf-8",
        )
        subprocess.run([compiler, *flags, str(counter_src), "-o", str(counter_exe), "-lpsapi"], check=True)
        counter_out = subprocess.check_output([str(counter_exe)], text=True, timeout=120)
        print("  ", counter_out.strip(), flush=True)
        _, checked_str, mismatch_str = counter_out.strip().splitlines()[-1].split()
        counter_checked = int(checked_str)
        counter_mismatches = int(mismatch_str)

        print("[2/3] Running exhaustive PAU Top-k brute-force oracle across all modes & bounds...", flush=True)
        cases = build_test_cases()
        case_reports = []
        total_mismatches = 0

        for case in cases:
            db_path = write_db(tmp_dir / f"{case['name']}.txt", case["sequences"])
            expected = exact_topk_pau(case["sequences"], case["gap"], case["k"], case["weights"])
            util_arg = format_util_arg(case["weights"])
            case_mismatches = []
            mode_summaries = {}

            for bound in BOUNDS:
                for mode in MODES:
                    got, summ = run_cpp_json(BIN_AU, db_path, case["gap"], case["k"], mode, bound, util_arg, compress=True)
                    if got != expected:
                        case_mismatches.append({
                            "mode": mode,
                            "bound": bound,
                            "compress": True,
                            "expected": expected,
                            "actual": got,
                        })
                    if mode == "dfom_full":
                        mode_summaries[bound] = summ
                        # Also test uncompressed support lists!
                        got_nc, _ = run_cpp_json(BIN_AU, db_path, case["gap"], case["k"], mode, bound, util_arg, compress=False)
                        if got_nc != expected:
                            case_mismatches.append({
                                "mode": mode,
                                "bound": bound,
                                "compress": False,
                                "expected": expected,
                                "actual": got_nc,
                            })

            # Cross-check with TNOSP when all weights are equal = 1
            if case["name"] == "all_equal_weights_tnosp_equiv" and BIN_TNOSP.exists():
                tnosp_out = subprocess.check_output(
                    [str(BIN_TNOSP), str(db_path), str(case["gap"][0]), str(case["gap"][1]), str(case["k"]), "dfom_full"],
                    text=True,
                )
                tnosp_items = []
                for line in tnosp_out.splitlines():
                    if line and line[0].isdigit():
                        _, pat, sup = line.split("\t")
                        tnosp_items.append((pat, int(sup)))
                expected_sup_only = [(p, s) for p, _, s in expected]
                if tnosp_items != expected_sup_only:
                    case_mismatches.append({
                        "mode": "tnosp_equiv",
                        "expected": expected_sup_only,
                        "actual": tnosp_items,
                    })

            total_mismatches += len(case_mismatches)
            case_reports.append({
                "case": case["name"],
                "num_sequences": len(case["sequences"]),
                "gap": list(case["gap"]),
                "k": case["k"],
                "weights": case["weights"],
                "expected_count": len(expected),
                "expected_top": expected[:5],
                "mismatches": case_mismatches,
                "dfom_full_wmax": mode_summaries.get("wmax", {}),
                "dfom_full_h": mode_summaries.get("h", {}),
            })

        print(f"  Checked {len(cases)} PAU test cases x (5 modes x 2 bounds + no-compress): {total_mismatches} mismatches", flush=True)

        # Print mandatory case verifications explicitly
        for rep in case_reports[:14]:
            print(f"    - {rep['case']}: expected={rep['expected_count']} top={rep['expected_top'][:3]} mismatches={len(rep['mismatches'])}")

    print("[3/3] Checking specific mandatory assertions (ABABCC branch keep, AAA=2, ABB tie, BA tie)...", flush=True)
    by_name = {r["case"]: r for r in case_reports}
    assert by_name["repeated_AAA_gap00"]["expected_top"][1] == ("AA", "2.000000000", 2) or any(
        x == ("AA", "2.000000000", 2) for x in by_name["repeated_AAA_gap00"]["expected_top"]
    )
    assert by_name["tie_support_ABB"]["expected_top"] == [("B", "2.000000000", 2)]
    assert by_name["tie_lex_BA"]["expected_top"] == [("A", "1.000000000", 1)]
    assert by_name["branch_keep_ABABCC"]["expected_top"] == [("B", "16.000000000", 2), ("AB", "10.000000000", 2)]
    assert by_name["empty_db"]["expected_top"] == []
    assert by_name["midpoint_round_half_up_exact"]["expected_top"] == [
        ("A", "1.000000001", 1),
        ("AB", "1.000000001", 1),
        ("ABC", "1.000000001", 1),
        ("BC", "1.000000001", 1),
    ]

    report_path = ROOT / "scratch" / "topk_au_exhaustive_verification.json"
    report = {
        "counter_oracle": {"checked": counter_checked, "mismatches": counter_mismatches},
        "pau_oracle_cases": len(cases),
        "pau_total_mismatches": total_mismatches,
        "cases": case_reports,
    }
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved verification report to {report_path}")

    if counter_mismatches > 0 or total_mismatches > 0:
        print("VERIFICATION FAILED!")
        return 1
    print("ALL EXHAUSTIVE PAU VERIFICATIONS PASSED 100%!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
