from __future__ import annotations

import csv
import ctypes
from ctypes import wintypes
import io
import json
import math
import os
import re
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter
import uuid
from pathlib import Path
from typing import Any

from .schemas import (
    AlgorithmInfo,
    BenchmarkRow,
    BenchmarkSummaryResponse,
    CompareAlgorithmResult,
    CompareRequest,
    CompareResponse,
    CompareRunSample,
    DatasetInfo,
    MetricStats,
    MineRequest,
    MineResponse,
    MiningConfig,
    MiningSummary,
    PatternResult,
    TraceRequest,
    TraceResponse,
)

HANP_ROOT = Path(__file__).resolve().parents[3]
CPP_DIR = HANP_ROOT / "C++"
CPP_SOURCE = CPP_DIR / "HANP-Miner-TopK-AU.cpp"
CPP_EXE = CPP_DIR / "HANP-Miner-TopK-AU.exe"
DATASET_DIR = HANP_ROOT / "DataSet"
SCALE_DATASET_DIR = HANP_ROOT / "scratch" / "dna_scale_data"
DEFAULT_BENCHMARK_CSV = CPP_DIR / "tnosp_benchmark_results.csv"
UPLOAD_DIR = Path(__file__).resolve().parents[1] / ".uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def ensure_miner_binary() -> Path:
    """Return path to HANP-Miner-TopK-AU.exe, compiling with g++ if missing or stale."""
    needs_build = not CPP_EXE.exists()
    if not needs_build and CPP_SOURCE.exists():
        needs_build = CPP_SOURCE.stat().st_mtime > CPP_EXE.stat().st_mtime
    if needs_build:
        if not CPP_SOURCE.exists():
            raise FileNotFoundError(f"C++ source not found: {CPP_SOURCE}")
        cmd = [
            "g++",
            "-std=c++17",
            "-O2",
            "-DNDEBUG",
            "-static",
            str(CPP_SOURCE),
            "-o",
            str(CPP_EXE),
            "-lpsapi",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            raise RuntimeError(f"Failed to compile {CPP_SOURCE.name}: {proc.stderr}")
    return CPP_EXE


def infer_suggested_util(alphabet: list[str]) -> str:
    lower_set = {c.lower() for c in alphabet}
    if lower_set.issubset({"a", "c", "g", "t"}):
        return "dna"
    if lower_set.issubset({"a", "b", "c", "d", "e", "f"}):
        return "sales"
    protein_chars = set("acdefghiklmnpqrstvwy")
    if lower_set.issubset(protein_chars):
        return "protein"
    return ",".join(f"{c}=1" for c in alphabet)


def inspect_dataset_file(path: Path, dataset_id: str, name: str, source: str) -> DatasetInfo:
    lines: list[str] = []
    with path.open("r", encoding="utf-8", errors="replace") as f:
        for raw in f:
            s = raw.rstrip("\r\n")
            if s:
                lines.append(s)
    total_symbols = sum(len(s) for s in lines)
    max_seq_len = max((len(s) for s in lines), default=0)
    alphabet = sorted({ch for s in lines for ch in s})
    return DatasetInfo(
        id=dataset_id,
        name=name,
        source=source,  # type: ignore[arg-type]
        num_sequences=len(lines),
        total_symbols=total_symbols,
        max_seq_len=max_seq_len,
        alphabet=alphabet,
        suggested_util=infer_suggested_util(alphabet),
    )


def list_sample_datasets() -> list[DatasetInfo]:
    items: list[DatasetInfo] = []
    if DATASET_DIR.exists():
        for p in sorted(DATASET_DIR.glob("*.txt")):
            if p.is_file():
                items.append(inspect_dataset_file(p, p.name, p.name, "sample"))
    if SCALE_DATASET_DIR.exists():
        for p in sorted(SCALE_DATASET_DIR.glob("*.txt")):
            if p.is_file():
                items.append(inspect_dataset_file(p, f"scale:{p.name}", p.name, "scale"))
    if UPLOAD_DIR.exists():
        for p in sorted(UPLOAD_DIR.glob("*.txt")):
            if p.is_file():
                # Stored as <uuid>__<orig_name>
                parts = p.name.split("__", 1)
                display_name = parts[1] if len(parts) == 2 else p.name
                items.append(inspect_dataset_file(p, f"upload:{p.name}", display_name, "upload"))
    return items


def save_uploaded_dataset(filename: str, content: bytes) -> DatasetInfo:
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename).name or "uploaded.txt")
    if not safe_name.lower().endswith(".txt"):
        safe_name += ".txt"
    uid = uuid.uuid4().hex[:10]
    stored_name = f"{uid}__{safe_name}"
    dest = UPLOAD_DIR / stored_name

    text = content.decode("utf-8", errors="replace")
    clean_lines = [line.rstrip("\r\n") for line in text.splitlines() if line.strip()]
    if not clean_lines:
        raise ValueError("Uploaded dataset contains no non-empty sequence lines.")
    dest.write_text("\n".join(clean_lines) + "\n", encoding="utf-8")
    return inspect_dataset_file(dest, f"upload:{stored_name}", safe_name, "upload")


def resolve_dataset_path(dataset_id: str) -> Path:
    if dataset_id.startswith("upload:"):
        fname = dataset_id[len("upload:") :]
        candidate = (UPLOAD_DIR / fname).resolve()
        if candidate.parent != UPLOAD_DIR.resolve() or not candidate.is_file():
            raise FileNotFoundError(f"Uploaded dataset not found: {dataset_id}")
        return candidate
    if dataset_id.startswith("scale:"):
        fname = dataset_id[len("scale:") :]
        candidate = (SCALE_DATASET_DIR / fname).resolve()
        if candidate.parent != SCALE_DATASET_DIR.resolve() or not candidate.is_file():
            raise FileNotFoundError(f"Scale dataset not found: {dataset_id}")
        return candidate
    candidate = (DATASET_DIR / dataset_id).resolve()
    if candidate.parent != DATASET_DIR.resolve() or not candidate.is_file():
        raise FileNotFoundError(f"Sample dataset not found: {dataset_id}")
    return candidate


def read_sequence_at(dataset_path: Path, seq_index: int) -> str:
    idx = 0
    with dataset_path.open("r", encoding="utf-8", errors="replace") as f:
        for raw in f:
            s = raw.rstrip("\r\n")
            if not s:
                continue
            if idx == seq_index:
                return s
            idx += 1
    raise IndexError(f"Sequence index {seq_index} out of range")


def normalize_cli_output(stdout: str, dataset_id: str, req: MineRequest, file_path: Path) -> MineResponse:
    """Fallback normalizer when CLI text format is returned instead of --json."""
    patterns: list[PatternResult] = []
    summary_dict: dict[str, Any] = {}
    tau = 0.0
    max_util = 0.0

    for line in stdout.splitlines():
        if line.startswith("Top-") and "max_util=" in line:
            m_max = re.search(r"max_util=([0-9.+-eE]+)", line)
            m_tau = re.search(r"tau=([0-9.+-eE]+)", line)
            if m_max:
                max_util = float(m_max.group(1))
            if m_tau:
                tau = float(m_tau.group(1))
        elif line.startswith("SUMMARY\t"):
            for token in line.split("\t")[1:]:
                if "=" in token:
                    k_str, v_str = token.split("=", 1)
                    summary_dict[k_str] = v_str
        elif line and line[0].isdigit():
            parts = line.split("\t")
            if len(parts) >= 5:
                au_val = float(parts[2])
                patterns.append(
                    PatternResult(
                        rank=int(parts[0]),
                        motif=parts[1],
                        au=au_val,
                        au_display=round(au_val, 3),
                        support=int(parts[3]),
                        length=int(parts[4]),
                    )
                )

    info = inspect_dataset_file(file_path, dataset_id, file_path.name, "sample")
    return MineResponse(
        config=MiningConfig(
            dataset_id=dataset_id,
            file=str(file_path),
            mingap=req.mingap,
            maxgap=req.maxgap,
            k=req.k,
            mode=summary_dict.get("mode", req.mode),
            util=summary_dict.get("util", req.util),
            max_util=max_util,
            num_sequences=info.num_sequences,
            max_seq_len=info.max_seq_len,
        ),
        summary=MiningSummary(
            mode=summary_dict.get("mode", req.mode),
            util=summary_dict.get("util", req.util),
            tau=float(summary_dict.get("tau", tau)),
            total_ms=float(summary_dict.get("total_ms", 0.0)),
            read_ms=float(summary_dict.get("read_ms", 0.0)),
            index_ms=float(summary_dict.get("index_ms", 0.0)),
            intersect_ms=float(summary_dict.get("intersect_ms", 0.0)),
            peak_ram_mb=float(summary_dict.get("peak_ram_mb", 0.0)),
            cands=int(summary_dict.get("cands", 0)),
            pruned_global=int(summary_dict.get("pruned_global", 0)),
            pruned_seq=int(summary_dict.get("pruned_seq", 0)),
            early_stops=int(summary_dict.get("early_stops", 0)),
            seq_calls=int(summary_dict.get("seq_calls", 0)),
            pos_checks=int(summary_dict.get("pos_checks", 0)),
            returned=int(summary_dict.get("returned", len(patterns))),
        ),
        patterns=patterns,
    )


def run_mining(req: MineRequest) -> MineResponse:
    if req.maxgap < req.mingap:
        raise ValueError("maxgap must be >= mingap")
    exe = ensure_miner_binary()
    dataset_path = resolve_dataset_path(req.dataset_id)

    cmd = [
        str(exe),
        str(dataset_path),
        str(req.mingap),
        str(req.maxgap),
        str(req.k),
        req.mode,
        "--util",
        req.util.strip() or "dna",
        "--json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, cwd=str(HANP_ROOT))
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "Unknown C++ error").strip()
        raise RuntimeError(err)

    stdout = proc.stdout.strip()
    if stdout.startswith("{"):
        raw = json.loads(stdout)
        cfg = raw["config"]
        cfg["dataset_id"] = req.dataset_id
        return MineResponse(
            config=MiningConfig(**cfg),
            summary=MiningSummary(**raw["summary"]),
            patterns=[PatternResult(**p) for p in raw["patterns"]],
        )
    return normalize_cli_output(stdout, req.dataset_id, req, dataset_path)


def run_trace(req: TraceRequest) -> TraceResponse:
    if req.maxgap < req.mingap:
        raise ValueError("maxgap must be >= mingap")
    exe = ensure_miner_binary()
    dataset_path = resolve_dataset_path(req.dataset_id)

    cmd = [
        str(exe),
        str(dataset_path),
        str(req.mingap),
        str(req.maxgap),
        "1",
        "--util",
        req.util.strip() or "dna",
        "--trace",
        req.motif,
        "--seq",
        str(req.seq_index),
        "--max-nodes",
        str(req.max_nodes),
        "--focus-pos",
        str(req.focus_pos),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, cwd=str(HANP_ROOT))
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "Unknown C++ trace error").strip()
        raise RuntimeError(err)

    raw = json.loads(proc.stdout)
    seq_idx = int(raw["seq_index"])
    sequence = read_sequence_at(dataset_path, seq_idx)

    return TraceResponse(
        dataset_id=req.dataset_id,
        motif=req.motif,
        mingap=req.mingap,
        maxgap=req.maxgap,
        seq_index=seq_idx,
        sequence_length=int(raw["sequence_length"]),
        num_sequences=int(raw["num_sequences"]),
        sequence=sequence,
        support=int(raw["support"]),
        total_support=int(raw["total_support"]),
        total_nodes=int(raw["total_nodes"]),
        total_edges=int(raw["total_edges"]),
        shown_nodes=int(raw["shown_nodes"]),
        shown_edges=int(raw["shown_edges"]),
        truncated=bool(raw["truncated"]),
        max_nodes=req.max_nodes,
        focus_pos=req.focus_pos,
        sequence_supports=raw["sequence_supports"],
        nodes=raw["nodes"],
        edges=raw["edges"],
        total_occurrences=int(raw["total_occurrences"]),
        occurrences=raw["occurrences"],
    )


def _pick_col(row_lower: dict[str, str], candidates: list[str], default: str = "") -> str:
    for key in candidates:
        if key in row_lower and row_lower[key] != "":
            return row_lower[key]
    return default


def parse_benchmark_csv(csv_text: str, filename: str) -> BenchmarkSummaryResponse:
    cleaned = csv_text.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(cleaned))
    if not reader.fieldnames:
        raise ValueError("CSV file has no header row.")

    rows: list[BenchmarkRow] = []
    for raw in reader:
        lower = {
            k.lstrip("\ufeff").strip().lower(): (v or "").strip()
            for k, v in raw.items()
            if k is not None and isinstance(v, str)
        }
        dataset = _pick_col(lower, ["dataset", "data", "db"])
        gap = _pick_col(lower, ["gap", "gaps"])
        if not gap and ("mingap" in lower and "maxgap" in lower):
            gap = f"[{lower['mingap']},{lower['maxgap']}]"
        k_str = _pick_col(lower, ["k", "topk", "top_k"])
        mode = _pick_col(lower, ["mode", "algorithm", "algo"])
        total_ms_str = _pick_col(lower, ["totalms", "total_ms", "timems", "time_ms", "runtimems", "runtime_ms"])
        ram_str = _pick_col(lower, ["peakrammb", "peak_ram_mb", "rammb", "ram_mb", "memorymb", "memory_mb"])

        if not dataset or not k_str or not mode or not total_ms_str:
            continue

        rows.append(
            BenchmarkRow(
                dataset=dataset,
                gap=gap or "[0,0]",
                k=int(float(k_str)),
                mode=mode,
                total_ms=float(total_ms_str),
                peak_ram_mb=float(ram_str or 0.0),
                index_ms=float(_pick_col(lower, ["indexms", "index_ms"], "0") or 0.0),
                intersect_ms=float(_pick_col(lower, ["intersectms", "intersect_ms"], "0") or 0.0),
                cands=int(float(_pick_col(lower, ["cands", "candidates"], "0") or 0)),
                pruned_global=int(float(_pick_col(lower, ["prunedglobal", "pruned_global"], "0") or 0)),
                pruned_seq=int(float(_pick_col(lower, ["prunedseq", "pruned_seq"], "0") or 0)),
                early_stops=int(float(_pick_col(lower, ["earlystops", "early_stops"], "0") or 0)),
                seq_calls=int(float(_pick_col(lower, ["seqcalls", "seq_calls"], "0") or 0)),
                pos_checks=int(float(_pick_col(lower, ["poschecks", "pos_checks"], "0") or 0)),
            )
        )

    if not rows:
        raise ValueError("No valid benchmark rows found in CSV (expected Dataset, Gap, K, Mode, TotalMs, PeakRamMB).")

    counts: dict[tuple[str, str, int, str], int] = {}
    for r in rows:
        key = (r.dataset, r.gap, r.k, r.mode)
        counts[key] = counts.get(key, 0) + 1

    datasets = sorted({r.dataset for r in rows})
    gaps = sorted({r.gap for r in rows})
    ks = sorted({r.k for r in rows})
    modes = list(dict.fromkeys(r.mode for r in rows))
    has_repeats = any(c > 1 for c in counts.values())

    return BenchmarkSummaryResponse(
        filename=filename,
        rows=rows,
        datasets=datasets,
        gaps=gaps,
        ks=ks,
        modes=modes,
        has_repeats=has_repeats,
    )


# ============================================================================
# Live Algorithm Comparison (Original vs Fast vs Top-K AU vs LowRAM)
# ============================================================================

MIB = 1024.0 * 1024.0
LEGACY_SUMMARY_RE = re.compile(
    r"The number of frequent patterns:\s*(\d+)\s*"
    r"The time-consuming:\s*(\d+)ms\.\s*"
    r"The number of calculation:\s*(\d+)"
)


class _ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]


def _get_process_peak_memory_mb(process: subprocess.Popen[bytes]) -> tuple[float, float]:
    query = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
    query.argtypes = (wintypes.HANDLE, ctypes.POINTER(_ProcessMemoryCounters), wintypes.DWORD)
    query.restype = wintypes.BOOL
    counters = _ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    if not query(int(process._handle), ctypes.byref(counters), counters.cb):  # type: ignore[attr-defined]
        return 0.0, 0.0
    return counters.PeakWorkingSetSize / MIB, counters.PeakPagefileUsage / MIB


ALGO_SPECS: list[dict[str, Any]] = [
    {
        "id": "hanp_orig",
        "name": "HANP-Miner Gốc",
        "binary": "HANP-Miner.exe",
        "mode": None,
        "category": "AU",
        "threshold_type": "minsup",
        "description": "Thuật toán HANP-Miner gốc (mảng tĩnh sDB[6000][200000], dùng ngưỡng minsup).",
    },
    {
        "id": "hanp_fast",
        "name": "HANP-Miner-Fast",
        "binary": "HANP-Miner-Fast.exe",
        "mode": None,
        "category": "AU",
        "threshold_type": "minsup",
        "description": "Bản tối ưu DFS cho ngưỡng minsup (vẫn cấp phát mảng tĩnh sDB).",
    },
    {
        "id": "topk_au_netgap",
        "name": "Top-K AU (NETGAP)",
        "binary": "HANP-Miner-TopK-AU.exe",
        "mode": "netgap",
        "category": "AU",
        "threshold_type": "topk",
        "description": "Top-K AU dùng bộ đếm Nettree NETGAP (bộ nhớ động).",
    },
    {
        "id": "topk_au_dfom",
        "name": "Top-K AU (DFOM Full)",
        "binary": "HANP-Miner-TopK-AU.exe",
        "mode": "dfom_full",
        "category": "AU",
        "threshold_type": "topk",
        "description": "Top-K AU với chỉ mục vị trí, cận AUUB và dừng sớm.",
    },
    {
        "id": "tnosp_netgap",
        "name": "TNOSP (NETGAP)",
        "binary": "HANP-Miner-Fast-TNOSP.exe",
        "mode": "netgap",
        "category": "Support",
        "threshold_type": "topk",
        "description": "Top-K Support TNOSP dùng Nettree tiêu chuẩn.",
    },
    {
        "id": "tnosp_full",
        "name": "TNOSP (DFOM Full)",
        "binary": "HANP-Miner-Fast-TNOSP.exe",
        "mode": "dfom_full",
        "category": "Support",
        "threshold_type": "topk",
        "description": "Top-K Support TNOSP dùng DFOM Full.",
    },
    {
        "id": "lowram_netgap",
        "name": "TNOSP LowRAM (NETGAP)",
        "binary": "HANP-Miner-Fast-TNOSP-LowRAM.exe",
        "mode": "netgap",
        "category": "Support",
        "threshold_type": "topk",
        "description": "Top-K Support LowRAM nén NetRange + SeqSupports.",
    },
    {
        "id": "lowram_full",
        "name": "TNOSP LowRAM (DFOM Full)",
        "binary": "HANP-Miner-Fast-TNOSP-LowRAM.exe",
        "mode": "dfom_full",
        "category": "Support",
        "threshold_type": "topk",
        "description": "Top-K Support LowRAM với DFOM Full tối ưu RAM & tốc độ.",
    },
]


def list_algorithms() -> list[AlgorithmInfo]:
    ensure_miner_binary()
    out: list[AlgorithmInfo] = []
    for spec in ALGO_SPECS:
        exe_path = CPP_DIR / spec["binary"]
        out.append(
            AlgorithmInfo(
                id=spec["id"],
                name=spec["name"],
                binary=spec["binary"],
                mode=spec["mode"],
                category=spec["category"],
                threshold_type=spec["threshold_type"],
                description=spec["description"],
                available=exe_path.is_file(),
            )
        )
    return out


def _quantile(sorted_vals: list[float], p: float) -> float:
    n = len(sorted_vals)
    if n == 0:
        return 0.0
    if n == 1:
        return sorted_vals[0]
    pos = (n - 1) * p
    lo = math.floor(pos)
    hi = math.ceil(pos)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def _compute_stats(vals: list[float]) -> MetricStats:
    s = sorted(vals)
    q1 = _quantile(s, 0.25)
    med = _quantile(s, 0.5)
    q3 = _quantile(s, 0.75)
    return MetricStats(
        median=round(med, 3),
        q1=round(q1, 3),
        q3=round(q3, 3),
        iqr=round(q3 - q1, 3),
        min=round(s[0], 3),
        max=round(s[-1], 3),
    )


def _run_once_measured(cmd: list[str], cwd: Path, timeout_sec: int) -> tuple[str, int | None, float, float, float, str]:
    t0 = perf_counter()
    proc = subprocess.Popen(cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    status = "ok"
    try:
        stdout_b, stderr_b = proc.communicate(timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        proc.kill()
        stdout_b, stderr_b = proc.communicate()
        status = "timeout"
    wall_ms = (perf_counter() - t0) * 1000.0
    ws_mb, commit_mb = _get_process_peak_memory_mb(proc)
    stdout = stdout_b.decode("utf-8", errors="replace")
    stderr = stderr_b.decode("utf-8", errors="replace")
    if status == "ok" and proc.returncode != 0:
        status = "error"
    return status, proc.returncode, wall_ms, ws_mb, commit_mb, (stdout if status == "ok" else (stderr or stdout))


def _derive_tau_for_dataset(dataset_path: Path, req: CompareRequest) -> float:
    exe = ensure_miner_binary()
    cmd = [
        str(exe),
        str(dataset_path),
        str(req.mingap),
        str(req.maxgap),
        str(req.k),
        "dfom_full",
        "--util",
        req.util.strip() or "dna",
        "--json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=req.timeout_sec, cwd=str(HANP_ROOT))
    if proc.returncode != 0:
        return 1.0
    raw = json.loads(proc.stdout)
    return float(raw["summary"]["tau"])


def run_algorithm_comparison(req: CompareRequest) -> CompareResponse:
    if req.maxgap < req.mingap:
        raise ValueError("maxgap must be >= mingap")
    ensure_miner_binary()
    dataset_path = resolve_dataset_path(req.dataset_id)
    ds_info = inspect_dataset_file(
        dataset_path,
        req.dataset_id,
        dataset_path.name.split("__", 1)[-1],
        "scale" if req.dataset_id.startswith("scale:") else ("upload" if req.dataset_id.startswith("upload:") else "sample"),
    )

    spec_map = {s["id"]: s for s in ALGO_SPECS}
    selected_specs = [spec_map[aid] for aid in req.algorithms if aid in spec_map]
    if not selected_specs:
        raise ValueError("Vui lòng chọn ít nhất một thuật toán hợp lệ.")

    needs_legacy = any(s["threshold_type"] == "minsup" for s in selected_specs)
    derived_tau: float | None = None
    minsup_used: float | None = None
    if needs_legacy:
        if req.minsup_override is not None:
            minsup_used = float(req.minsup_override)
        else:
            derived_tau = _derive_tau_for_dataset(dataset_path, req)
            minsup_used = max(1.0, derived_tau)

    results: list[CompareAlgorithmResult] = []
    dna_only = {c.lower() for c in ds_info.alphabet}.issubset({"a", "c", "g", "t"})

    with TemporaryDirectory(prefix="hanp-compare-") as td:
        tmp_cwd = Path(td)
        for spec in selected_specs:
            exe_path = CPP_DIR / spec["binary"]
            if not exe_path.is_file():
                results.append(
                    CompareAlgorithmResult(
                        id=spec["id"],
                        name=spec["name"],
                        binary=spec["binary"],
                        category=spec["category"],
                        status="skipped",
                        note=f"Không tìm thấy {spec['binary']}",
                    )
                )
                continue

            # Guard legacy static-array binaries
            if spec["threshold_type"] == "minsup":
                if ds_info.num_sequences > 6000 or ds_info.max_seq_len >= 200000:
                    results.append(
                        CompareAlgorithmResult(
                            id=spec["id"],
                            name=spec["name"],
                            binary=spec["binary"],
                            category=spec["category"],
                            status="skipped",
                            note="Vượt giới hạn bộ nhớ tĩnh K=6000, N=200000 của bản gốc.",
                        )
                    )
                    continue
                if not dna_only:
                    results.append(
                        CompareAlgorithmResult(
                            id=spec["id"],
                            name=spec["name"],
                            binary=spec["binary"],
                            category=spec["category"],
                            status="skipped",
                            note="Bản gốc chỉ gán sẵn trọng số DNA {a,c,g,t}.",
                        )
                    )
                    continue
                if req.util.strip().lower() not in ("dna", ""):
                    note_prefix = "Dùng trọng số DNA mặc định của bản gốc; "
                else:
                    note_prefix = ""
            else:
                note_prefix = ""

            # Build command
            if spec["binary"] == "HANP-Miner.exe":
                ms_int = max(1, int(math.floor(minsup_used or 1.0)))
                cmd = [str(exe_path), str(dataset_path), str(req.mingap), str(req.maxgap), str(ms_int)]
                threshold_label = f"minsup={ms_int}"
            elif spec["binary"] == "HANP-Miner-Fast.exe":
                ms_val = max(0.001, (minsup_used or 1.0) - 1e-3)
                cmd = [str(exe_path), str(dataset_path), str(req.mingap), str(req.maxgap), f"{ms_val:.3f}"]
                threshold_label = f"minsup={ms_val:.3f}"
            elif spec["binary"] == "HANP-Miner-TopK-AU.exe":
                cmd = [
                    str(exe_path),
                    str(dataset_path),
                    str(req.mingap),
                    str(req.maxgap),
                    str(req.k),
                    spec["mode"],
                    "--util",
                    req.util.strip() or "dna",
                    "--json",
                ]
                threshold_label = f"k={req.k}"
            else:
                cmd = [
                    str(exe_path),
                    str(dataset_path),
                    str(req.mingap),
                    str(req.maxgap),
                    str(req.k),
                    spec["mode"],
                    "--quiet",
                ]
                threshold_label = f"k={req.k}"

            run_samples: list[CompareRunSample] = []
            algo_status: str = "ok"
            err_note = ""

            for r_idx in range(req.repeats):
                st, _rc, wall_ms, ws_mb, commit_mb, out_text = _run_once_measured(cmd, tmp_cwd, req.timeout_sec)
                if st != "ok":
                    algo_status = st
                    err_note = out_text.strip()[:240] or f"Exit status {st}"
                    break

                internal_ms = wall_ms
                patterns_cnt = 0
                cands_cnt = 0

                if spec["threshold_type"] == "minsup":
                    m = LEGACY_SUMMARY_RE.search(out_text)
                    if m:
                        patterns_cnt, elapsed_ms, cands_cnt = map(int, m.groups())
                        internal_ms = float(elapsed_ms)
                elif spec["binary"] == "HANP-Miner-TopK-AU.exe":
                    parsed = json.loads(out_text)
                    internal_ms = float(parsed["summary"]["total_ms"])
                    patterns_cnt = int(parsed["summary"]["returned"])
                    cands_cnt = int(parsed["summary"]["cands"])
                else:
                    lines = out_text.splitlines()
                    summary_line = next((ln for ln in reversed(lines) if ln.startswith("SUMMARY\t")), "")
                    if summary_line:
                        fields = dict(tok.split("=", 1) for tok in summary_line.split("\t")[1:] if "=" in tok)
                        internal_ms = float(fields.get("total_ms", wall_ms))
                        patterns_cnt = int(fields.get("returned", 0))
                        cands_cnt = int(fields.get("cands", 0))

                run_samples.append(
                    CompareRunSample(
                        run_index=r_idx + 1,
                        wall_ms=round(wall_ms, 3),
                        internal_ms=round(internal_ms, 3),
                        peak_ws_mb=round(ws_mb, 3),
                        peak_commit_mb=round(commit_mb, 3),
                        patterns=patterns_cnt,
                        candidates=cands_cnt,
                    )
                )

            if algo_status != "ok" or not run_samples:
                results.append(
                    CompareAlgorithmResult(
                        id=spec["id"],
                        name=spec["name"],
                        binary=spec["binary"],
                        category=spec["category"],
                        status=algo_status,  # type: ignore[arg-type]
                        note=err_note,
                        threshold_used=threshold_label,
                    )
                )
                continue

            results.append(
                CompareAlgorithmResult(
                    id=spec["id"],
                    name=spec["name"],
                    binary=spec["binary"],
                    category=spec["category"],
                    status="ok",
                    note=(note_prefix + spec["description"]).strip(),
                    threshold_used=threshold_label,
                    repeats=len(run_samples),
                    wall_ms=_compute_stats([x.wall_ms for x in run_samples]),
                    internal_ms=_compute_stats([x.internal_ms for x in run_samples]),
                    peak_ws_mb=_compute_stats([x.peak_ws_mb for x in run_samples]),
                    peak_commit_mb=_compute_stats([x.peak_commit_mb for x in run_samples]),
                    patterns_returned=run_samples[-1].patterns,
                    candidates=run_samples[-1].candidates,
                    runs=run_samples,
                )
            )

    return CompareResponse(
        dataset=ds_info,
        k=req.k,
        mingap=req.mingap,
        maxgap=req.maxgap,
        util=req.util,
        repeats=req.repeats,
        derived_tau=derived_tau,
        minsup_used=minsup_used,
        results=results,
    )
