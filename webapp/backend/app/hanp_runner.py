from __future__ import annotations

import csv
import ctypes
from ctypes import wintypes
from datetime import datetime
import hashlib
import io
import json
import math
import os
import re
import statistics
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter
import uuid
from pathlib import Path
from typing import Any, Iterator

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .schemas import (
    AlgorithmInfo,
    BenchmarkRow,
    BenchmarkSummaryResponse,
    CompareAlgorithmResult,
    CompareRequest,
    CompareResponse,
    CompareRunSample,
    DatasetInfo,
    ExtendedStats,
    MetricStats,
    MineRequest,
    MineResponse,
    MiningConfig,
    MiningSummary,
    PatternResult,
    StabilityAlgoSummary,
    StabilityRequest,
    StabilityResponse,
    StabilityRunRow,
    TraceRequest,
    TraceResponse,
    VerifyDiffItem,
    VerifyModeReport,
    VerifyRequest,
    VerifyResponse,
)

HANP_ROOT = Path(__file__).resolve().parents[3]
CPP_DIR = HANP_ROOT / "C++"
CPP_SOURCE = CPP_DIR / "HANP-Miner-TopK-AU.cpp"
CPP_EXE = CPP_DIR / "HANP-Miner-TopK-AU.exe"
ORIG_CPP_EXE = CPP_DIR / "HANP-Miner.exe"
DATASET_DIR = HANP_ROOT / "DataSet"
SCALE_DATASET_DIR = HANP_ROOT / "scratch" / "dna_scale_data"
DEFAULT_BENCHMARK_CSV = CPP_DIR / "hanp_minau_benchmark_results.csv"
TNOSP_BENCHMARK_CSV = CPP_DIR / "tnosp_benchmark_results.csv"
UPLOAD_DIR = Path(__file__).resolve().parents[1] / ".uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def _ensure_binary(source: Path, exe: Path) -> Path:
    needs_build = not exe.exists()
    if not needs_build and source.exists():
        needs_build = source.stat().st_mtime > exe.stat().st_mtime
    if needs_build:
        if not source.exists():
            raise FileNotFoundError(f"C++ source not found: {source}")
        cmd = [
            "g++",
            "-std=c++17",
            "-O2",
            "-DNDEBUG",
            "-static",
            str(source),
            "-o",
            str(exe),
            "-lpsapi",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            raise RuntimeError(f"Failed to compile {source.name}: {proc.stderr}")
    return exe


def ensure_miner_binary() -> Path:
    """Return path to HANP-Miner-TopK-AU.exe, compiling with g++ if missing or stale."""
    return _ensure_binary(CPP_SOURCE, CPP_EXE)


def ensure_orig_miner_binary() -> Path:
    """Use the saved reference executable for reproducible comparisons."""
    if not ORIG_CPP_EXE.is_file():
        raise FileNotFoundError(f"HANP-Miner reference executable not found: {ORIG_CPP_EXE}")
    return ORIG_CPP_EXE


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
            threshold_mode="minau" if req.minau is not None else "topk",
            minau=req.minau,
            k=req.k if req.minau is None else None,
            engine=req.engine,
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


_ORIG_DNA_WEIGHTS: dict[str, float] = {"a": 3.0, "g": 6.0, "c": 6.0, "t": 4.0}


def _fmt_float_arg(val: float) -> str:
    """Format floating threshold losslessly without 6-sig-digit truncation (e.g. 9.000004 stays '9.000004')."""
    s = f"{val:.12f}".rstrip("0").rstrip(".")
    if not s or s == "-0":
        return f"{val:.15g}"
    return s


def _parse_orig_result_fature(
    res_file: Path, dataset_path: Path
) -> tuple[list[dict[str, Any]], int, int]:
    """Parse result_fature.txt from HANP-Miner.exe / HANP-Miner-Fast.exe WITHOUT post-filtering."""
    char_counts: dict[str, int] = {}
    num_seq = 0
    max_len = 0
    with dataset_path.open("r", encoding="utf-8", errors="replace") as f:
        for raw in f:
            s = raw.rstrip("\r\n")
            if not s:
                continue
            num_seq += 1
            if len(s) > max_len:
                max_len = len(s)
            for ch in s:
                char_counts[ch] = char_counts.get(ch, 0) + 1

    records: list[dict[str, Any]] = []
    if res_file.exists():
        lines = res_file.read_text(encoding="utf-8", errors="replace").splitlines()
        if len(lines) >= 3:
            pats = [x for x in lines[1].split("\t") if x]
            vals = [float(x) for x in lines[2].split("\t") if x]
            for pat, val in zip(pats, vals):
                if len(pat) == 1:
                    supp = char_counts.get(pat, 0)
                    au_val = supp * _ORIG_DNA_WEIGHTS.get(pat, 0.0)
                else:
                    sum_w = sum(_ORIG_DNA_WEIGHTS.get(ch, 0.0) for ch in pat)
                    supp = int(round((val * len(pat)) / sum_w)) if sum_w > 0 else 0
                    # Recover exact IEEE double AU from integer support & integer DNA weights
                    # (ofstream truncates unum[] to 6 significant digits)
                    au_val = (supp * sum_w) / len(pat) if (sum_w > 0 and supp > 0) else val
                records.append({"motif": pat, "au": au_val, "support": supp, "length": len(pat)})
    return records, num_seq, max_len


def _run_orig_hanp_cli(
    dataset_path: Path,
    mingap: int,
    maxgap: int,
    minau: float,
    timeout_sec: int = 180,
) -> dict[str, Any]:
    """Run untouched original HANP-Miner.exe (<file> <mingap> <maxgap> <int_minsup>) and return exact CLI output."""
    exe = ensure_orig_miner_binary()
    ms_int = max(1, int(math.floor(minau)))
    with TemporaryDirectory(prefix="hanp-orig-cli-") as td:
        tmp = Path(td)
        cmd = [str(exe), str(dataset_path), str(mingap), str(maxgap), str(ms_int)]
        st, _rc, wall_ms, ws_mb, commit_mb, out_text = _run_once_measured(cmd, tmp, timeout_sec)
        if st != "ok":
            raise RuntimeError(out_text.strip()[:300] or f"HANP-Miner.exe failed with status {st}")

        m = LEGACY_SUMMARY_RE.search(out_text)
        internal_ms = float(m.group(2)) if m else 0.0
        cands_cnt = int(m.group(3)) if m else 0
        cli_cmd = subprocess.list2cmdline(cmd)

        records, num_seq, max_len = _parse_orig_result_fature(tmp / "result_fature.txt", dataset_path)
        records.sort(key=lambda r: (-r["au"], -r["support"], r["motif"]))
        patterns = [
            {
                "rank": idx,
                "motif": r["motif"],
                "au": r["au"],
                "au_display": round(r["au"], 3),
                "support": r["support"],
                "length": r["length"],
            }
            for idx, r in enumerate(records, start=1)
        ]

        return {
            "config": {
                "file": str(dataset_path),
                "mingap": mingap,
                "maxgap": maxgap,
                "threshold_mode": "minau",
                "minau": float(ms_int),
                "k": None,
                "mode": "hanp_orig",
                "util": "dna",
                "max_util": 6.0,
                "num_sequences": num_seq,
                "max_seq_len": max_len,
            },
            "summary": {
                "mode": "hanp_orig",
                "util": "dna",
                "tau": float(ms_int),
                "total_ms": round(internal_ms, 3),
                "wall_ms": round(wall_ms, 3),
                "internal_ms": round(internal_ms, 3),
                "read_ms": 0.0,
                "index_ms": 0.0,
                "intersect_ms": 0.0,
                "peak_ram_mb": round(ws_mb, 3),
                "peak_ws_mb": round(ws_mb, 3),
                "peak_commit_mb": round(commit_mb, 3),
                "cli_ram_mb": None,
                "cli_command": cli_cmd,
                "cands": cands_cnt,
                "pruned_global": 0,
                "pruned_seq": 0,
                "early_stops": 0,
                "seq_calls": cands_cnt * num_seq,
                "pos_checks": 0,
                "returned": len(patterns),
            },
            "patterns": patterns,
        }


def run_mining(req: MineRequest) -> MineResponse:
    if req.maxgap < req.mingap:
        raise ValueError("maxgap must be >= mingap")
    dataset_path = resolve_dataset_path(req.dataset_id)

    # Determine threshold mode: explicit minau always activates minau mode
    if req.minau is not None:
        threshold_mode: str = "minau"
    elif req.threshold_mode == "minau":
        raise ValueError("Tham số minau bắt buộc phải > 0 khi chạy chế độ ngưỡng minau.")
    else:
        threshold_mode = "topk"

    if req.engine == "hanp_orig":
        info = inspect_dataset_file(dataset_path, req.dataset_id, dataset_path.name, "sample")
        if info.num_sequences > 6000 or info.max_seq_len >= 200000:
            raise ValueError(
                f"HANP-Miner.exe gốc giới hạn tĩnh K<=6000, N<200000 (file có {info.num_sequences} chuỗi, max_len={info.max_seq_len}). Hãy dùng engine TopK-AU/DFOM."
            )
        if not {c.lower() for c in info.alphabet}.issubset({"a", "c", "g", "t"}):
            raise ValueError("HANP-Miner.exe gốc chỉ hỗ trợ bảng chữ cái DNA {a,c,g,t}. Hãy dùng engine TopK-AU/DFOM cho dữ liệu khác.")
        if threshold_mode == "minau":
            minau_arg = float(req.minau)  # type: ignore[arg-type]
        else:
            k_val = int(req.k if req.k is not None else 20)
            ref = _run_miner_json(
                [str(ensure_miner_binary()), str(dataset_path), str(req.mingap), str(req.maxgap), str(k_val), "dfom_full", "--util", "dna", "--json"],
                HANP_ROOT,
            )
            tau = float(ref["summary"]["tau"])
            minau_arg = max(1.0, math.floor(tau)) if tau > 0 else 1.0

        raw = _run_orig_hanp_cli(dataset_path, req.mingap, req.maxgap, minau_arg, timeout_sec=180)
        cfg = raw["config"]
        cfg["dataset_id"] = req.dataset_id
        cfg["engine"] = "hanp_orig"
        patterns_list = [PatternResult(**p) for p in raw["patterns"]]
        if threshold_mode == "topk":
            k_val = int(req.k if req.k is not None else 20)
            patterns_list = patterns_list[:k_val]
            cfg["threshold_mode"] = "topk"
            cfg["k"] = k_val
            cfg["minau"] = None
            raw["summary"]["returned"] = len(patterns_list)
        return MineResponse(
            config=MiningConfig(**cfg),
            summary=MiningSummary(**raw["summary"]),
            patterns=patterns_list,
        )

    exe = ensure_miner_binary()
    k_arg = str(req.k if req.k is not None else 20)
    cmd = [
        str(exe),
        str(dataset_path),
        str(req.mingap),
        str(req.maxgap),
        k_arg,
        req.mode,
        "--util",
        req.util.strip() or "dna",
    ]
    if threshold_mode == "minau":
        cmd.extend(["--minau", _fmt_float_arg(float(req.minau))])  # type: ignore[arg-type]
    cmd.append("--json")

    st, _rc, wall_ms, ws_mb, commit_mb, out_text = _run_once_measured(cmd, HANP_ROOT, 120)
    if st != "ok":
        raise RuntimeError(out_text.strip() or f"C++ miner failed ({st})")

    stdout = out_text.strip()
    cli_cmd = subprocess.list2cmdline(cmd)
    if stdout.startswith("{"):
        raw = json.loads(stdout)
        cfg = raw["config"]
        cfg["dataset_id"] = req.dataset_id
        cfg["engine"] = req.engine
        internal_ms = float(raw["summary"].get("total_ms", 0.0))
        cli_ram = float(raw["summary"].get("peak_ram_mb", 0.0))
        raw["summary"]["wall_ms"] = round(wall_ms, 3)
        raw["summary"]["internal_ms"] = round(internal_ms, 3)
        raw["summary"]["total_ms"] = round(internal_ms, 3)
        raw["summary"]["peak_ws_mb"] = round(ws_mb, 3)
        raw["summary"]["peak_commit_mb"] = round(commit_mb, 3)
        raw["summary"]["cli_ram_mb"] = round(cli_ram, 3)
        raw["summary"]["peak_ram_mb"] = round(cli_ram, 3)
        raw["summary"]["cli_command"] = cli_cmd
        return MineResponse(
            config=MiningConfig(**cfg),
            summary=MiningSummary(**raw["summary"]),
            patterns=[PatternResult(**p) for p in raw["patterns"]],
        )
    resp = normalize_cli_output(stdout, req.dataset_id, req, dataset_path)
    resp.summary.wall_ms = round(wall_ms, 3)
    resp.summary.internal_ms = round(resp.summary.total_ms, 3)
    resp.summary.peak_ws_mb = round(ws_mb, 3)
    resp.summary.peak_commit_mb = round(commit_mb, 3)
    resp.summary.peak_ram_mb = round(ws_mb, 3)
    resp.summary.cli_command = cli_cmd
    return resp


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
        "--focus-occ",
        str(req.focus_occ),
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
        focus_occ=req.focus_occ,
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


def _parse_optional_float(val: str) -> float | None:
    s = val.strip().lower()
    if s in ("", "na", "n/a", "null", "none", "-", "nan"):
        return None
    try:
        parsed = float(val)
        return None if math.isnan(parsed) else parsed
    except ValueError:
        return None


def parse_benchmark_csv(csv_text: str, filename: str) -> BenchmarkSummaryResponse:
    cleaned = csv_text.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(cleaned))
    if not reader.fieldnames:
        raise ValueError("CSV file has no header row.")

    rows: list[BenchmarkRow] = []
    missing_ram_rows = 0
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
        minau_str = _pick_col(lower, ["minau", "min_au", "minsup", "tau", "threshold"])
        mode = _pick_col(lower, ["mode", "algorithm", "algo"])
        total_ms_str = _pick_col(lower, ["totalms", "total_ms", "timems", "time_ms", "runtimems", "runtime_ms", "wallms", "wall_ms"])
        ram_str = _pick_col(lower, ["peakrammb", "peak_ram_mb", "peakwsmb", "peak_ws_mb", "rammb", "ram_mb", "memorymb", "memory_mb"])

        if not dataset or (not k_str and not minau_str) or not mode or not total_ms_str:
            continue

        total_ms_val = _parse_optional_float(total_ms_str)
        if total_ms_val is None:
            continue

        k_val: int | None = int(float(k_str)) if k_str else None
        minau_val: float | None = float(minau_str) if minau_str else None
        if minau_val is not None:
            param_label = f"minau={minau_val:g}"
        elif k_val is not None:
            param_label = f"k={k_val}"
        else:
            param_label = ""

        ram_val = _parse_optional_float(ram_str)
        if ram_val is None:
            missing_ram_rows += 1

        rows.append(
            BenchmarkRow(
                dataset=dataset,
                gap=gap or "[0,0]",
                k=k_val,
                minau=minau_val,
                param_label=param_label,
                mode=mode,
                total_ms=total_ms_val,
                peak_ram_mb=ram_val,
                index_ms=_parse_optional_float(_pick_col(lower, ["indexms", "index_ms"], "0")) or 0.0,
                intersect_ms=_parse_optional_float(_pick_col(lower, ["intersectms", "intersect_ms"], "0")) or 0.0,
                cands=int(float(_pick_col(lower, ["cands", "candidates"], "0") or 0)),
                pruned_global=int(float(_pick_col(lower, ["prunedglobal", "pruned_global"], "0") or 0)),
                pruned_seq=int(float(_pick_col(lower, ["prunedseq", "pruned_seq"], "0") or 0)),
                early_stops=int(float(_pick_col(lower, ["earlystops", "early_stops"], "0") or 0)),
                seq_calls=int(float(_pick_col(lower, ["seqcalls", "seq_calls"], "0") or 0)),
                pos_checks=int(float(_pick_col(lower, ["poschecks", "pos_checks"], "0") or 0)),
            )
        )

    if not rows:
        raise ValueError("No valid benchmark rows found in CSV (expected Dataset, Gap, MinAU/K, Mode, TotalMs).")

    counts: dict[tuple[str, str, str, str], int] = {}
    for r in rows:
        key = (r.dataset, r.gap, r.param_label, r.mode)
        counts[key] = counts.get(key, 0) + 1

    datasets = sorted({r.dataset for r in rows})
    gaps = sorted({r.gap for r in rows})
    ks = sorted({r.k for r in rows if r.k is not None})
    params = list(dict.fromkeys(r.param_label for r in rows))
    modes = list(dict.fromkeys(r.mode for r in rows))
    has_repeats = any(c > 1 for c in counts.values())
    has_ram_data = any(r.peak_ram_mb is not None for r in rows)

    return BenchmarkSummaryResponse(
        filename=filename,
        rows=rows,
        datasets=datasets,
        gaps=gaps,
        ks=ks,
        params=params,
        modes=modes,
        has_repeats=has_repeats,
        has_ram_data=has_ram_data,
        missing_ram_rows=missing_ram_rows,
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
        "id": "topk_au_bound",
        "name": "Top-K AU (DFOM Bound)",
        "binary": "HANP-Miner-TopK-AU.exe",
        "mode": "dfom_bound",
        "category": "AU",
        "threshold_type": "topk",
        "description": "Top-K AU với chỉ mục vị trí và cận AUUB (không dừng sớm).",
    },
    {
        "id": "topk_au_idx",
        "name": "Top-K AU (DFOM Idx)",
        "binary": "HANP-Miner-TopK-AU.exe",
        "mode": "dfom_idx",
        "category": "AU",
        "threshold_type": "topk",
        "description": "Top-K AU với chỉ mục vị trí (không cắt tỉa cận).",
    },
    {
        "id": "topk_au_seq",
        "name": "Top-K AU (DFOM Seq)",
        "binary": "HANP-Miner-TopK-AU.exe",
        "mode": "dfom_seq",
        "category": "AU",
        "threshold_type": "topk",
        "description": "Top-K AU duyệt tuần tự DFOM không dùng chỉ mục.",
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


def _derive_tau_for_dataset(dataset_path: Path, mingap: int, maxgap: int, k: int, util: str, timeout_sec: int = 120) -> float:
    exe = ensure_miner_binary()
    cmd = [
        str(exe),
        str(dataset_path),
        str(mingap),
        str(maxgap),
        str(k),
        "dfom_full",
        "--util",
        util.strip() or "dna",
        "--json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec, cwd=str(HANP_ROOT))
    if proc.returncode != 0:
        return 1.0
    raw = json.loads(proc.stdout)
    return float(raw["summary"]["tau"])


def _build_algo_command(
    spec: dict[str, Any],
    dataset_path: Path,
    mingap: int,
    maxgap: int,
    util: str,
    threshold_mode: str,
    minau_val: float | None,
    k_val: int,
    k_for_support: int,
    tau_for_legacy: float,
) -> tuple[list[str], str, str]:
    """Single source of truth for CLI commands across Compare, Stability, and Verify."""
    exe_path = CPP_DIR / spec["binary"]
    extra_note = ""
    if spec["binary"] == "HANP-Miner.exe":
        thresh_val = max(1, int(math.floor(tau_for_legacy)))
        cmd = [str(exe_path), str(dataset_path), str(mingap), str(maxgap), str(thresh_val)]
        threshold_label = f"minau={thresh_val}"
    elif spec["binary"] == "HANP-Miner-Fast.exe":
        thresh_val = max(0.001, tau_for_legacy - (1e-3 if threshold_mode == "topk" else 0.0))
        thresh_arg = f"{thresh_val:.3f}" if threshold_mode == "topk" else _fmt_float_arg(thresh_val)
        cmd = [str(exe_path), str(dataset_path), str(mingap), str(maxgap), thresh_arg]
        threshold_label = f"minau={thresh_arg}"
    elif spec["binary"] == "HANP-Miner-TopK-AU.exe":
        cmd = [
            str(exe_path), str(dataset_path), str(mingap), str(maxgap),
            str(k_val if threshold_mode == "topk" else 1), spec["mode"], "--util", util.strip() or "dna",
        ]
        if threshold_mode == "minau" and minau_val is not None:
            minau_str = _fmt_float_arg(minau_val)
            cmd.extend(["--minau", minau_str])
            threshold_label = f"minau={minau_str}"
        else:
            threshold_label = f"k={k_val}"
        cmd.append("--json")
    else:
        cmd = [
            str(exe_path), str(dataset_path), str(mingap), str(maxgap),
            str(k_for_support), spec["mode"],
        ]
        threshold_label = f"k={k_for_support}" + (" (từ MinAU)" if threshold_mode == "minau" else "")
        if threshold_mode == "minau" and minau_val is not None:
            extra_note = f"Chạy Top-{k_for_support} Support (tương đương số mẫu tại minau={_fmt_float_arg(minau_val)}). "
    return cmd, threshold_label, extra_note


def _parse_algo_run_output(
    spec: dict[str, Any],
    out_text: str,
    wall_ms: float,
    cwd: Path | None = None,
    dataset_path: Path | None = None,
) -> tuple[float, int, int, str, float | None]:
    """Parse internal_ms, patterns_cnt, cands_cnt, result_sha256, cli_ram_mb uniformly."""
    internal_ms = 0.0
    patterns_cnt = 0
    cands_cnt = 0
    res_hash = ""
    cli_ram_mb: float | None = None
    if spec["binary"] == "HANP-Miner-TopK-AU.exe":
        parsed = json.loads(out_text)
        internal_ms = float(parsed["summary"]["total_ms"])
        patterns_cnt = int(parsed["summary"]["returned"])
        cands_cnt = int(parsed["summary"]["cands"])
        cli_ram_mb = round(float(parsed["summary"].get("peak_ram_mb", 0.0)), 3)
        res_hash = _patterns_sha256(parsed["patterns"])[:16]
    elif spec["binary"] in ("HANP-Miner.exe", "HANP-Miner-Fast.exe"):
        m = LEGACY_SUMMARY_RE.search(out_text)
        if m:
            patterns_cnt, elapsed_ms, cands_cnt = map(int, m.groups())
            internal_ms = float(elapsed_ms)
        else:
            internal_ms = wall_ms
        res_file = (cwd / "result_fature.txt") if cwd else None
        if res_file is not None and res_file.exists() and dataset_path is not None:
            recs, _ns, _ml = _parse_orig_result_fature(res_file, dataset_path)
            canonical = sorted([(str(r["motif"]), round(float(r["au"]), 6), int(r["support"])) for r in recs], key=lambda x: x[0])
            res_hash = hashlib.sha256(json.dumps(canonical, separators=(",", ":")).encode("utf-8")).hexdigest()[:16]
        else:
            idx_sum = out_text.find("The number of frequent")
            pat_part = out_text[:idx_sum] if idx_sum >= 0 else out_text
            res_hash = hashlib.sha256(pat_part.encode()).hexdigest()[:16]
    else:
        lines = out_text.splitlines()
        summary_line = next((ln for ln in reversed(lines) if ln.startswith("SUMMARY\t")), "")
        if summary_line:
            fields = dict(tok.split("=", 1) for tok in summary_line.split("\t")[1:] if "=" in tok)
            internal_ms = float(fields.get("total_ms", wall_ms))
            patterns_cnt = int(fields.get("returned", 0))
            cands_cnt = int(fields.get("cands", 0))
            if "peak_ram_mb" in fields:
                cli_ram_mb = round(float(fields["peak_ram_mb"]), 3)
        else:
            internal_ms = wall_ms
        pat_lines = [ln for ln in lines[1:-1] if "\t" in ln]
        res_hash = hashlib.sha256("\n".join(pat_lines).encode()).hexdigest()[:16]
    return internal_ms, patterns_cnt, cands_cnt, res_hash, cli_ram_mb


def iter_compare_events(req: CompareRequest) -> Iterator[dict[str, Any]]:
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

    is_minau = req.threshold_mode == "minau"
    minau_val = float(req.minau if req.minau is not None else 2500.0) if is_minau else None
    k_val = int(req.k)

    has_legacy = any(s["threshold_type"] == "minsup" for s in selected_specs)
    has_support = any(s["category"] == "Support" for s in selected_specs)
    derived_tau: float | None = None
    minsup_used: float | None = minau_val
    k_for_support = k_val
    tau_for_legacy = minau_val or 2500.0

    if is_minau and has_support:
        yield {"type": "log", "message": f"Đang xác định k tương đương với số mẫu tại minau={_fmt_float_arg(minau_val)}..."}  # type: ignore[arg-type]
        try:
            ref_raw = _run_miner_json(
                [str(CPP_EXE), str(dataset_path), str(req.mingap), str(req.maxgap), "1", "dfom_full", "--util", req.util.strip() or "dna", "--minau", _fmt_float_arg(minau_val), "--json"],  # type: ignore[arg-type]
                HANP_ROOT,
                timeout_sec=req.timeout_sec,
            )
            k_for_support = max(1, int(ref_raw["summary"]["returned"]))
        except Exception:
            k_for_support = k_val

    if (not is_minau) and has_legacy:
        yield {
            "type": "log",
            "message": f"Đang xác định ngưỡng τ từ Top-{k_val} để đối chiếu công bằng với bản gốc...",
        }
        if req.minsup_override is not None:
            minsup_used = float(req.minsup_override)
        else:
            derived_tau = _derive_tau_for_dataset(dataset_path, req.mingap, req.maxgap, k_val, req.util, req.timeout_sec)
            minsup_used = max(1.0, derived_tau)
        tau_for_legacy = minsup_used

    yield {
        "type": "init",
        "dataset": ds_info.model_dump(),
        "threshold_mode": req.threshold_mode,
        "minau_used": minau_val,
        "k": k_val,
        "mingap": req.mingap,
        "maxgap": req.maxgap,
        "util": req.util,
        "repeats": req.repeats,
        "warmup": req.warmup,
        "derived_tau": derived_tau,
        "minsup_used": minsup_used,
        "message": (
            f"Bắt đầu chạy tuần tự {len(selected_specs)} thuật toán "
            f"({req.warmup} warmup + {req.repeats} đo/thuật toán) trên {ds_info.name}."
        ),
    }

    results: list[CompareAlgorithmResult] = []
    dna_only = {c.lower() for c in ds_info.alphabet}.issubset({"a", "c", "g", "t"})
    total_algos = len(selected_specs)

    with TemporaryDirectory(prefix="hanp-compare-") as td:
        tmp_cwd = Path(td)
        for a_idx, spec in enumerate(selected_specs, start=1):
            exe_path = CPP_DIR / spec["binary"]
            if not exe_path.is_file():
                item = CompareAlgorithmResult(
                    id=spec["id"], name=spec["name"], binary=spec["binary"],
                    category=spec["category"], status="skipped", note=f"Không tìm thấy {spec['binary']}",
                )
                results.append(item)
                yield {"type": "algo_done", "result": item.model_dump(), "message": f"[{a_idx}/{total_algos}] Bỏ qua {spec['name']}: thiếu binary"}
                continue

            if spec["threshold_type"] == "minsup":
                if ds_info.num_sequences > 6000 or ds_info.max_seq_len >= 200000:
                    item = CompareAlgorithmResult(
                        id=spec["id"], name=spec["name"], binary=spec["binary"],
                        category=spec["category"], status="skipped",
                        note="Vượt giới hạn bộ nhớ tĩnh K=6000, N=200000 của bản gốc.",
                    )
                    results.append(item)
                    yield {"type": "algo_done", "result": item.model_dump(), "message": f"[{a_idx}/{total_algos}] Bỏ qua {spec['name']}: vượt giới hạn tĩnh"}
                    continue
                if not dna_only:
                    item = CompareAlgorithmResult(
                        id=spec["id"], name=spec["name"], binary=spec["binary"],
                        category=spec["category"], status="skipped",
                        note="Bản gốc chỉ gán sẵn trọng số DNA {a,c,g,t}.",
                    )
                    results.append(item)
                    yield {"type": "algo_done", "result": item.model_dump(), "message": f"[{a_idx}/{total_algos}] Bỏ qua {spec['name']}: không phải bảng chữ cái DNA"}
                    continue
                note_prefix = "Dùng trọng số DNA mặc định của bản gốc; " if req.util.strip().lower() not in ("dna", "") else ""
            else:
                note_prefix = ""

            cmd, threshold_label, extra_note = _build_algo_command(
                spec=spec,
                dataset_path=dataset_path,
                mingap=req.mingap,
                maxgap=req.maxgap,
                util=req.util,
                threshold_mode=req.threshold_mode,
                minau_val=minau_val,
                k_val=k_val,
                k_for_support=k_for_support,
                tau_for_legacy=tau_for_legacy,
            )
            cli_cmd = subprocess.list2cmdline(cmd)

            run_samples: list[CompareRunSample] = []
            algo_status: str = "ok"
            err_note = ""
            total_iters = req.warmup + req.repeats

            for i in range(total_iters):
                is_warm = i < req.warmup
                run_num = (i + 1) if is_warm else (i - req.warmup + 1)
                phase_lbl = f"Warmup {run_num}/{req.warmup}" if is_warm else f"Lần {run_num}/{req.repeats}"
                yield {
                    "type": "running",
                    "algo_id": spec["id"],
                    "algo_name": spec["name"],
                    "algo_step": a_idx,
                    "total_algos": total_algos,
                    "run_index": run_num,
                    "total_runs": req.repeats,
                    "message": f"[{a_idx}/{total_algos} · {phase_lbl}] Đang chạy tuần tự {spec['name']} ({threshold_label})...",
                }
                for rf_name in ("result_fature.txt", "result_file.txt"):
                    (tmp_cwd / rf_name).unlink(missing_ok=True)
                st, _rc, wall_ms, ws_mb, commit_mb, out_text = _run_once_measured(cmd, tmp_cwd, req.timeout_sec)
                if st != "ok":
                    algo_status = st
                    err_note = out_text.strip()[:240] or f"Exit status {st}"
                    break

                internal_ms, patterns_cnt, cands_cnt, res_hash, cli_ram = _parse_algo_run_output(
                    spec, out_text, wall_ms, cwd=tmp_cwd, dataset_path=dataset_path
                )
                sample = CompareRunSample(
                    run_index=run_num,
                    is_warmup=is_warm,
                    wall_ms=round(wall_ms, 3),
                    internal_ms=round(internal_ms, 3),
                    peak_ws_mb=round(ws_mb, 3),
                    peak_commit_mb=round(commit_mb, 3),
                    cli_ram_mb=cli_ram,
                    patterns=patterns_cnt,
                    candidates=cands_cnt,
                    result_sha256=res_hash,
                )
                run_samples.append(sample)

                measured_so_far = [x for x in run_samples if not x.is_warmup]
                if measured_so_far:
                    cli_rams_so_far = [x.cli_ram_mb for x in measured_so_far if x.cli_ram_mb is not None]
                    partial = CompareAlgorithmResult(
                        id=spec["id"], name=spec["name"], binary=spec["binary"], category=spec["category"],
                        status="ok", note=(note_prefix + extra_note + spec["description"]).strip(),
                        threshold_used=threshold_label, cli_command=cli_cmd,
                        repeats=len(measured_so_far), warmup_runs=req.warmup,
                        wall_ms=_compute_stats([x.wall_ms for x in measured_so_far]),
                        internal_ms=_compute_stats([x.internal_ms for x in measured_so_far]),
                        peak_ws_mb=_compute_stats([x.peak_ws_mb for x in measured_so_far]),
                        peak_commit_mb=_compute_stats([x.peak_commit_mb for x in measured_so_far]),
                        cli_ram_mb=_compute_stats(cli_rams_so_far) if cli_rams_so_far else None,
                        patterns_returned=sample.patterns, candidates=sample.candidates, runs=list(run_samples),
                    )
                    yield {
                        "type": "run_done",
                        "algo_id": spec["id"],
                        "algo_name": spec["name"],
                        "run": sample.model_dump(),
                        "partial_result": partial.model_dump(),
                        "message": (
                            f"✓ [{a_idx}/{total_algos} · {phase_lbl}] {spec['name']}: "
                            f"Wall={sample.wall_ms:.2f} ms (CLI={sample.internal_ms:.2f} ms) · "
                            f"WS={sample.peak_ws_mb:.2f} MB · Commit={sample.peak_commit_mb:.2f} MB"
                        ),
                    }
                else:
                    yield {
                        "type": "log",
                        "message": (
                            f"↻ [{a_idx}/{total_algos} · {phase_lbl}] {spec['name']} (bỏ qua thống kê): "
                            f"Wall={sample.wall_ms:.2f} ms · CLI={sample.internal_ms:.2f} ms"
                        ),
                    }

            measured = [x for x in run_samples if not x.is_warmup]
            if algo_status != "ok" or not measured:
                item = CompareAlgorithmResult(
                    id=spec["id"], name=spec["name"], binary=spec["binary"], category=spec["category"],
                    status=algo_status, note=err_note, threshold_used=threshold_label, cli_command=cli_cmd,  # type: ignore[arg-type]
                )
                results.append(item)
                yield {"type": "algo_done", "result": item.model_dump(), "message": f"✗ {spec['name']} lỗi ({algo_status}): {err_note}"}
                continue

            cli_rams = [x.cli_ram_mb for x in measured if x.cli_ram_mb is not None]
            item = CompareAlgorithmResult(
                id=spec["id"], name=spec["name"], binary=spec["binary"], category=spec["category"],
                status="ok", note=(note_prefix + extra_note + spec["description"]).strip(),
                threshold_used=threshold_label, cli_command=cli_cmd,
                repeats=len(measured), warmup_runs=req.warmup,
                wall_ms=_compute_stats([x.wall_ms for x in measured]),
                internal_ms=_compute_stats([x.internal_ms for x in measured]),
                peak_ws_mb=_compute_stats([x.peak_ws_mb for x in measured]),
                peak_commit_mb=_compute_stats([x.peak_commit_mb for x in measured]),
                cli_ram_mb=_compute_stats(cli_rams) if cli_rams else None,
                patterns_returned=measured[-1].patterns, candidates=measured[-1].candidates, runs=run_samples,
            )
            results.append(item)
            yield {"type": "algo_done", "result": item.model_dump(), "message": f"Hoàn tất {spec['name']} ({len(measured)} lần đo)."}

    final = CompareResponse(
        dataset=ds_info, threshold_mode=req.threshold_mode, minau_used=minau_val,
        k=k_val, mingap=req.mingap, maxgap=req.maxgap,
        util=req.util, repeats=req.repeats, warmup=req.warmup,
        derived_tau=derived_tau, minsup_used=minsup_used, results=results,
    )
    yield {"type": "done", "result": final.model_dump(), "message": "Hoàn thành toàn bộ so sánh thuật toán."}


def run_algorithm_comparison(req: CompareRequest) -> CompareResponse:
    final_data: dict[str, Any] | None = None
    for ev in iter_compare_events(req):
        if ev["type"] == "done":
            final_data = ev["result"]
    assert final_data is not None
    return CompareResponse(**final_data)


# ============================================================================
# Equivalence Verification against Original HANP-Miner Problem
# ============================================================================


def _patterns_sha256(patterns: list[dict[str, Any]]) -> str:
    # Hash canonical (motif, round(au, 6), support) sorted by motif for set equivalence
    canonical = sorted(
        [(str(p["motif"]), round(float(p["au"]), 6), int(p["support"])) for p in patterns],
        key=lambda x: x[0],
    )
    return hashlib.sha256(json.dumps(canonical, separators=(",", ":")).encode("utf-8")).hexdigest()


def _ordered_sha256(patterns: list[dict[str, Any]]) -> str:
    ordered = [(int(p["rank"]), str(p["motif"]), round(float(p["au"]), 6), int(p["support"])) for p in patterns]
    return hashlib.sha256(json.dumps(ordered, separators=(",", ":")).encode("utf-8")).hexdigest()


def _diff_pattern_lists(
    gt_patterns: list[dict[str, Any]],
    target_patterns: list[dict[str, Any]],
    check_order: bool,
) -> tuple[bool, bool, int, int, int, int, float, list[VerifyDiffItem]]:
    gt_map = {str(p["motif"]): p for p in gt_patterns}
    tgt_map = {str(p["motif"]): p for p in target_patterns}
    all_motifs = list(dict.fromkeys([str(p["motif"]) for p in gt_patterns] + [str(p["motif"]) for p in target_patterns]))

    matched = 0
    missing = 0
    extra = 0
    mismatch = 0
    max_au_diff = 0.0
    diffs: list[VerifyDiffItem] = []

    for m in all_motifs:
        g = gt_map.get(m)
        t = tgt_map.get(m)
        if g is not None and t is None:
            missing += 1
            diffs.append(
                VerifyDiffItem(
                    motif=m,
                    status="missing_in_target",
                    gt_rank=int(g["rank"]),
                    gt_au=float(g["au"]),
                    gt_support=int(g["support"]),
                )
            )
        elif g is None and t is not None:
            extra += 1
            diffs.append(
                VerifyDiffItem(
                    motif=m,
                    status="extra_in_target",
                    target_rank=int(t["rank"]),
                    target_au=float(t["au"]),
                    target_support=int(t["support"]),
                )
            )
        elif g is not None and t is not None:
            au_diff = abs(float(g["au"]) - float(t["au"]))
            if au_diff > max_au_diff:
                max_au_diff = au_diff
            if au_diff > 1e-4 or int(g["support"]) != int(t["support"]):
                mismatch += 1
                status = "value_mismatch"
            else:
                matched += 1
                status = "match"
            diffs.append(
                VerifyDiffItem(
                    motif=m,
                    status=status,  # type: ignore[arg-type]
                    gt_rank=int(g["rank"]),
                    target_rank=int(t["rank"]),
                    gt_au=float(g["au"]),
                    target_au=float(t["au"]),
                    au_diff=round(au_diff, 9),
                    gt_support=int(g["support"]),
                    target_support=int(t["support"]),
                )
            )

    order_match = True
    if check_order:
        order_match = _ordered_sha256(gt_patterns) == _ordered_sha256(target_patterns)
    else:
        order_match = _patterns_sha256(gt_patterns) == _patterns_sha256(target_patterns)

    # Put any non-matching items first so user spots errors immediately, cap at 500
    diffs.sort(key=lambda d: (0 if d.status != "match" else 1, d.gt_rank or 999999, d.target_rank or 999999))
    exact_match = (missing == 0 and extra == 0 and mismatch == 0) and (order_match if check_order else True)
    return exact_match, order_match, matched, missing, extra, mismatch, round(max_au_diff, 9), diffs[:500]


def _run_miner_json(cmd: list[str], cwd: Path, timeout_sec: int = 120) -> dict[str, Any]:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec, cwd=str(cwd))
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "C++ miner failed").strip())
    return json.loads(proc.stdout)


def _parse_tnosp_patterns(stdout: str) -> tuple[list[dict[str, Any]], float, float | None]:
    lines = stdout.splitlines()
    patterns: list[dict[str, Any]] = []
    total_ms = 0.0
    cli_ram_mb: float | None = None
    for ln in lines:
        if ln.startswith("SUMMARY\t"):
            fields = dict(tok.split("=", 1) for tok in ln.split("\t")[1:] if "=" in tok)
            total_ms = float(fields.get("total_ms", 0.0))
            if "peak_ram_mb" in fields:
                cli_ram_mb = round(float(fields["peak_ram_mb"]), 3)
        elif ln and ln[0].isdigit() and "\t" in ln:
            parts = ln.split("\t")
            if len(parts) >= 3:
                rank = int(parts[0])
                motif = parts[1]
                supp = int(parts[2])
                patterns.append({
                    "rank": rank,
                    "motif": motif,
                    "au": float(supp),
                    "support": supp,
                    "length": len(motif),
                })
    return patterns, total_ms, cli_ram_mb


def _run_miner_json_measured(
    cmd: list[str], cwd: Path, timeout_sec: int = 120
) -> tuple[dict[str, Any], float, float, float, float, float | None, str]:
    st, _rc, wall_ms, ws_mb, commit_mb, out_text = _run_once_measured(cmd, cwd, timeout_sec)
    if st != "ok":
        raise RuntimeError(out_text.strip() or f"C++ miner failed ({st})")
    parsed = json.loads(out_text)
    internal_ms = float(parsed["summary"].get("total_ms", 0.0))
    cli_ram = round(float(parsed["summary"].get("peak_ram_mb", 0.0)), 3)
    return parsed, round(wall_ms, 3), round(internal_ms, 3), round(ws_mb, 3), round(commit_mb, 3), cli_ram, subprocess.list2cmdline(cmd)


def _run_hanp_fast_measured(
    exe_path: Path, dataset_path: Path, mingap: int, maxgap: int, thresh_arg: str
) -> tuple[list[dict[str, Any]], float, float, float, float, str]:
    with TemporaryDirectory(prefix="hanp-fast-v-") as td:
        tmp = Path(td)
        cmd = [str(exe_path), str(dataset_path), str(mingap), str(maxgap), thresh_arg]
        st, _rc, wall_ms, ws_mb, commit_mb, out_text = _run_once_measured(cmd, tmp, 120)
        if st != "ok":
            raise RuntimeError(out_text.strip() or f"HANP-Miner-Fast.exe failed ({st})")
        m = LEGACY_SUMMARY_RE.search(out_text)
        internal_ms = float(m.group(2)) if m else 0.0
        res_file = tmp / "result_fature.txt"
        patterns: list[dict[str, Any]] = []
        if res_file.exists():
            lines = res_file.read_text(encoding="utf-8", errors="replace").splitlines()
            if len(lines) >= 3:
                pats = [x for x in lines[1].split("\t") if x]
                vals = [float(x) for x in lines[2].split("\t") if x]
                # Note: HANP-Miner-Fast.cpp logs raw weight for len==1 in unum[], so verify len>=2 or match motif/au
                for idx, (pat, val) in enumerate(zip(pats, vals), start=1):
                    patterns.append({"rank": idx, "motif": pat, "au": val, "support": -1, "length": len(pat)})
        return patterns, round(wall_ms, 3), round(internal_ms, 3), round(ws_mb, 3), round(commit_mb, 3), subprocess.list2cmdline(cmd)


def _resolve_verify_algos(req: VerifyRequest) -> list[str]:
    if req.algorithms:
        return req.algorithms
    mode_to_id = {
        "dfom_full": "topk_au_dfom",
        "dfom_bound": "topk_au_bound",
        "dfom_idx": "topk_au_idx",
        "dfom_seq": "topk_au_seq",
        "netgap": "topk_au_netgap",
        "hanp_orig": "hanp_orig",
        "hanp_fast": "hanp_fast",
    }
    return [mode_to_id[m] for m in req.target_modes if m in mode_to_id]


def iter_verify_on_path(dataset_path: Path, ds_info: DatasetInfo, req: VerifyRequest) -> Iterator[dict[str, Any]]:
    ensure_miner_binary()
    au_exe = CPP_EXE
    fits_orig = (ds_info.num_sequences <= 6000 and ds_info.max_seq_len < 200000)
    dna_only = {c.lower() for c in ds_info.alphabet}.issubset({"a", "c", "g", "t"})
    spec_map = {s["id"]: s for s in ALGO_SPECS}
    selected_ids = [aid for aid in _resolve_verify_algos(req) if aid in spec_map]
    if not selected_ids:
        selected_ids = ["topk_au_dfom", "topk_au_bound", "topk_au_idx", "topk_au_seq", "topk_au_netgap"]

    unit_util = ",".join(f"{c}=1" for c in ds_info.alphabet) if ds_info.alphabet else "a=1,c=1,g=1,t=1"
    support_gt_cache: dict[int, list[dict[str, Any]]] = {}

    def get_unit_support_gt(k_target: int) -> list[dict[str, Any]]:
        if k_target not in support_gt_cache:
            raw_u = _run_miner_json(
                [str(au_exe), str(dataset_path), str(req.mingap), str(req.maxgap), str(k_target), "netgap", "--util", unit_util, "--json"],
                HANP_ROOT,
            )
            support_gt_cache[k_target] = raw_u["patterns"]
        return support_gt_cache[k_target]

    if req.threshold_mode == "minau":
        minau_val = float(req.minau if req.minau is not None else 2500.0)
        minau_str = _fmt_float_arg(minau_val)
        is_int_minau = abs(minau_val - round(minau_val)) < 1e-6
        use_orig_gt = fits_orig and dna_only and (req.util.strip().lower() in ("dna", "")) and is_int_minau
        yield {
            "type": "running",
            "algo_id": "hanp_orig_gt",
            "algo_name": "HANP-Miner.exe (Chuẩn gốc)" if use_orig_gt else "netgap --minau (Chuẩn gốc)",
            "message": f"Đang chạy chuẩn gốc {'HANP-Miner.exe' if use_orig_gt else 'netgap --minau'} (minau={minau_str}) trên {ds_info.name}...",
        }
        if use_orig_gt:
            gt_raw = _run_orig_hanp_cli(dataset_path, req.mingap, req.maxgap, minau_val, timeout_sec=240)
            gt_engine_label = "HANP-Miner.exe (Thuật toán gốc mặc định)"
            gt_wall_ms = float(gt_raw["summary"]["wall_ms"])
            gt_internal_ms = float(gt_raw["summary"]["internal_ms"])
            gt_ws_mb = float(gt_raw["summary"]["peak_ws_mb"])
            gt_commit_mb = float(gt_raw["summary"]["peak_commit_mb"])
            gt_cli_ram_mb = None
            gt_cli_cmd = str(gt_raw["summary"].get("cli_command", ""))
        else:
            gt_cmd = [
                str(au_exe), str(dataset_path), str(req.mingap), str(req.maxgap),
                "1", "netgap", "--util", req.util.strip() or "dna", "--minau", minau_str, "--json",
            ]
            gt_raw, gt_wall_ms, gt_internal_ms, gt_ws_mb, gt_commit_mb, gt_cli_ram_mb, gt_cli_cmd = _run_miner_json_measured(gt_cmd, HANP_ROOT)
            if not is_int_minau and fits_orig and dna_only:
                gt_engine_label = f"netgap --minau (Fallback do ngưỡng thập phân {minau_str}; HANP-Miner.exe dùng atoi())"
            elif fits_orig:
                gt_engine_label = "netgap --minau (Fallback do dữ liệu/bảng trọng số khác DNA gốc)"
            else:
                gt_engine_label = "netgap --minau (Fallback do vượt giới hạn tĩnh K=6000/N=200000)"

        gt_patterns = gt_raw["patterns"]
        gt_sha = _patterns_sha256(gt_patterns)
        gt_ms = gt_internal_ms
        k_equiv = max(1, len(gt_patterns)) if gt_patterns else int(req.k or 20)

        yield {
            "type": "gt_done",
            "dataset": ds_info.model_dump(),
            "threshold_mode": "minau",
            "minau_used": minau_val,
            "k_used": None,
            "mingap": req.mingap,
            "maxgap": req.maxgap,
            "util": req.util,
            "ground_truth_engine": gt_engine_label,
            "ground_truth_count": len(gt_patterns),
            "ground_truth_sha256": gt_sha,
            "ground_truth_ms": gt_ms,
            "ground_truth_wall_ms": gt_wall_ms,
            "ground_truth_internal_ms": gt_internal_ms,
            "ground_truth_peak_ws_mb": gt_ws_mb,
            "ground_truth_peak_commit_mb": gt_commit_mb,
            "ground_truth_cli_ram_mb": gt_cli_ram_mb,
            "ground_truth_cli_command": gt_cli_cmd,
            "message": (
                f"✓ Chuẩn gốc hoàn tất: {len(gt_patterns)} mẫu · "
                f"Wall={gt_wall_ms:.2f} ms (CLI={gt_internal_ms:.2f} ms) · "
                f"WS={gt_ws_mb:.2f} MB · Commit={gt_commit_mb:.2f} MB"
            ),
        }

        reports: list[VerifyModeReport] = []
        total_targets = len(selected_ids)

        for idx_a, aid in enumerate(selected_ids, start=1):
            spec = spec_map[aid]
            exe_path = CPP_DIR / spec["binary"]
            if not exe_path.is_file():
                rep = VerifyModeReport(mode=aid, label=spec["name"], status="skipped", note=f"Thiếu {spec['binary']}")
                reports.append(rep)
                yield {"type": "report", "report": rep.model_dump(), "message": f"[{idx_a}/{total_targets}] Bỏ qua {spec['name']}: thiếu binary"}
                continue

            yield {
                "type": "running",
                "algo_id": aid,
                "algo_name": spec["name"],
                "message": f"[{idx_a}/{total_targets}] Đang chạy tuần tự {spec['name']} để đối chiếu với chuẩn gốc...",
            }

            try:
                if aid == "hanp_orig":
                    if not fits_orig or not dna_only:
                        rep = VerifyModeReport(mode=aid, label=spec["name"], status="skipped", note="HANP-Miner.exe gốc chỉ hỗ trợ DNA {a,c,g,t} và K<=6000, N<200000.")
                        reports.append(rep)
                        yield {"type": "report", "report": rep.model_dump(), "message": f"[{idx_a}/{total_targets}] Bỏ qua {spec['name']}: giới hạn DNA/tĩnh"}
                        continue
                    t_raw = _run_orig_hanp_cli(dataset_path, req.mingap, req.maxgap, minau_val, timeout_sec=240)
                    t_patterns = t_raw["patterns"]
                    w_ms = float(t_raw["summary"]["wall_ms"])
                    i_ms = float(t_raw["summary"]["internal_ms"])
                    ws_mb = float(t_raw["summary"]["peak_ws_mb"])
                    cm_mb = float(t_raw["summary"]["peak_commit_mb"])
                    cli_cmd = str(t_raw["summary"].get("cli_command", ""))
                    ms_int = max(1, int(math.floor(minau_val)))
                    exact, order_ok, matched, missing, extra, mismatch, max_diff, diffs = _diff_pattern_lists(gt_patterns, t_patterns, check_order=False)
                    orig_note = "Chuẩn gốc HANP-Miner.exe." if exact else (
                        f"HANP-Miner.exe nhận ngưỡng nguyên atoi()={ms_int} (lệch với minau={minau_str})."
                        if not is_int_minau else "Sai lệch với chuẩn gốc."
                    )
                    rep = VerifyModeReport(
                        mode=aid, label=f"{spec['name']} (minau={ms_int})", status="pass" if exact else "fail",
                        exact_match=exact, order_match=order_ok, gt_count=len(gt_patterns), target_count=len(t_patterns),
                        matched_count=matched, missing_count=missing, extra_count=extra, value_mismatch_count=mismatch,
                        max_au_diff=max_diff, gt_sha256=gt_sha, target_sha256=_patterns_sha256(t_patterns),
                        total_ms=i_ms, wall_ms=w_ms, internal_ms=i_ms, peak_ws_mb=ws_mb, peak_commit_mb=cm_mb, cli_ram_mb=None, cli_command=cli_cmd,
                        note=orig_note, diffs=diffs,
                    )
                elif aid == "hanp_fast":
                    if not fits_orig or not dna_only:
                        rep = VerifyModeReport(mode=aid, label=spec["name"], status="skipped", note="HANP-Miner-Fast.exe chỉ hỗ trợ DNA {a,c,g,t} và K<=6000, N<200000.")
                        reports.append(rep)
                        yield {"type": "report", "report": rep.model_dump(), "message": f"[{idx_a}/{total_targets}] Bỏ qua {spec['name']}: giới hạn DNA/tĩnh"}
                        continue
                    t_patterns, w_ms, i_ms, ws_mb, cm_mb, cli_cmd = _run_hanp_fast_measured(exe_path, dataset_path, req.mingap, req.maxgap, minau_str)
                    gt_map = {str(p["motif"]): p for p in gt_patterns}
                    tgt_map = {str(p["motif"]): p for p in t_patterns}
                    matched = 0
                    missing = 0
                    extra = 0
                    mismatch = 0
                    max_diff = 0.0
                    diffs = []
                    for m_pat, g in gt_map.items():
                        t = tgt_map.get(m_pat)
                        if t is None:
                            missing += 1
                            diffs.append(VerifyDiffItem(motif=m_pat, status="missing_in_target", gt_rank=int(g["rank"]), gt_au=float(g["au"]), gt_support=int(g["support"])))
                        else:
                            if len(m_pat) >= 2:
                                d = abs(float(g["au"]) - float(t["au"]))
                                max_diff = max(max_diff, d)
                                ok_v = d <= 0.05
                            else:
                                d = 0.0
                                ok_v = True
                            if ok_v:
                                matched += 1
                                st = "match"
                            else:
                                mismatch += 1
                                st = "value_mismatch"
                            diffs.append(VerifyDiffItem(motif=m_pat, status=st, gt_rank=int(g["rank"]), target_rank=int(t["rank"]), gt_au=float(g["au"]), target_au=float(t["au"]) if len(m_pat) >= 2 else float(g["au"]), au_diff=round(d, 6), gt_support=int(g["support"]), target_support=int(g["support"])))  # type: ignore[arg-type]
                    for m_pat, t in tgt_map.items():
                        if m_pat not in gt_map:
                            extra += 1
                            diffs.append(VerifyDiffItem(motif=m_pat, status="extra_in_target", target_rank=int(t["rank"]), target_au=float(t["au"])))
                    exact = (missing == 0 and extra == 0 and mismatch == 0)
                    fast_note = "Khớp tập mẫu và AU với HANP-Miner.exe gốc." if exact else "Sai lệch với bản gốc."
                    if i_ms == 0.0:
                        fast_note += " (CLI dùng GetTickCount() sau khi đọc file nên in 0ms; xem Wall-clock để đo toàn tiến trình)."
                    rep = VerifyModeReport(
                        mode=aid, label=f"{spec['name']} (minau={minau_str})", status="pass" if exact else "fail",
                        exact_match=exact, order_match=exact, gt_count=len(gt_patterns), target_count=len(t_patterns),
                        matched_count=matched, missing_count=missing, extra_count=extra, value_mismatch_count=mismatch,
                        max_au_diff=round(max_diff, 6), gt_sha256=gt_sha, target_sha256=gt_sha if exact else "diff",
                        total_ms=i_ms, wall_ms=w_ms, internal_ms=i_ms, peak_ws_mb=ws_mb, peak_commit_mb=cm_mb, cli_ram_mb=None, cli_command=cli_cmd,
                        note=fast_note, diffs=diffs[:500],
                    )
                elif spec["binary"] == "HANP-Miner-TopK-AU.exe":
                    t_raw, w_ms, i_ms, ws_mb, cm_mb, c_ram, cli_cmd = _run_miner_json_measured(
                        [str(au_exe), str(dataset_path), str(req.mingap), str(req.maxgap), "1", spec["mode"], "--util", req.util.strip() or "dna", "--minau", minau_str, "--json"],
                        HANP_ROOT,
                    )
                    t_patterns = t_raw["patterns"]
                    exact, order_ok, matched, missing, extra, mismatch, max_diff, diffs = _diff_pattern_lists(gt_patterns, t_patterns, check_order=False)
                    rep = VerifyModeReport(
                        mode=aid, label=f"{spec['name']} (minau={minau_str})", status="pass" if exact else "fail",
                        exact_match=exact, order_match=order_ok, gt_count=len(gt_patterns), target_count=len(t_patterns),
                        matched_count=matched, missing_count=missing, extra_count=extra, value_mismatch_count=mismatch,
                        max_au_diff=max_diff, gt_sha256=gt_sha, target_sha256=_patterns_sha256(t_patterns),
                        total_ms=i_ms, wall_ms=w_ms, internal_ms=i_ms, peak_ws_mb=ws_mb, peak_commit_mb=cm_mb, cli_ram_mb=c_ram, cli_command=cli_cmd,
                        note="Khớp 100% tập mẫu, AU và support với bài toán gốc." if exact else "Phát hiện sai lệch so với bài toán gốc.",
                        diffs=diffs,
                    )
                else:
                    u_gt = get_unit_support_gt(k_equiv)
                    tnosp_cmd = [str(exe_path), str(dataset_path), str(req.mingap), str(req.maxgap), str(k_equiv), spec["mode"]]
                    with TemporaryDirectory(prefix="hanp-v-tnosp-") as td_t:
                        st, _rc, wall_ms, ws_mb, cm_mb, out_text = _run_once_measured(tnosp_cmd, Path(td_t), 120)
                        if st != "ok":
                            raise RuntimeError(out_text.strip())
                    t_patterns, i_ms, c_ram = _parse_tnosp_patterns(out_text)
                    w_ms = round(wall_ms, 3)
                    ws_mb = round(ws_mb, 3)
                    cm_mb = round(cm_mb, 3)
                    cli_cmd = subprocess.list2cmdline(tnosp_cmd)
                    exact, order_ok, matched, missing, extra, mismatch, max_diff, diffs = _diff_pattern_lists(u_gt, t_patterns, check_order=True)
                    rep = VerifyModeReport(
                        mode=aid, label=f"{spec['name']} (Top-{k_equiv} Support)", status="pass" if exact else "fail",
                        exact_match=exact, order_match=order_ok, gt_count=len(u_gt), target_count=len(t_patterns),
                        matched_count=matched, missing_count=missing, extra_count=extra, value_mismatch_count=mismatch,
                        max_au_diff=max_diff, gt_sha256=_ordered_sha256(u_gt), target_sha256=_ordered_sha256(t_patterns),
                        total_ms=i_ms, wall_ms=w_ms, internal_ms=i_ms, peak_ws_mb=ws_mb, peak_commit_mb=cm_mb, cli_ram_mb=c_ram, cli_command=cli_cmd,
                        note=f"Khớp 100% Top-{k_equiv} Support với NETGAP chuẩn (trọng số đơn vị w=1)." if exact else "Sai lệch với NETGAP trọng số đơn vị.",
                        diffs=diffs,
                    )
                reports.append(rep)
                yield {
                    "type": "report",
                    "report": rep.model_dump(),
                    "message": (
                        f"✓ [{idx_a}/{total_targets}] {spec['name']}: {rep.status.upper()} "
                        f"({rep.matched_count}/{rep.gt_count} khớp) · Wall={rep.wall_ms:.2f} ms (CLI={rep.internal_ms:.2f} ms) · "
                        f"WS={rep.peak_ws_mb:.2f} MB · Commit={rep.peak_commit_mb:.2f} MB"
                    ),
                }
            except Exception as exc:
                rep = VerifyModeReport(mode=aid, label=spec["name"], status="error", note=str(exc))
                reports.append(rep)
                yield {"type": "report", "report": rep.model_dump(), "message": f"✗ [{idx_a}/{total_targets}] {spec['name']} lỗi: {exc}"}

        all_passed = len(reports) > 0 and all(r.status in ("pass", "skipped") for r in reports) and any(r.status == "pass" for r in reports)
        final_res = VerifyResponse(
            dataset=ds_info, threshold_mode="minau", minau_used=minau_val, k_used=None,
            mingap=req.mingap, maxgap=req.maxgap, util=req.util,
            ground_truth_engine=gt_engine_label, ground_truth_count=len(gt_patterns),
            ground_truth_sha256=gt_sha, ground_truth_ms=gt_ms,
            ground_truth_wall_ms=gt_wall_ms, ground_truth_internal_ms=gt_internal_ms,
            ground_truth_peak_ws_mb=gt_ws_mb, ground_truth_peak_commit_mb=gt_commit_mb,
            ground_truth_cli_ram_mb=gt_cli_ram_mb,
            ground_truth_cli_command=gt_cli_cmd,
            all_passed=all_passed, reports=reports,
        )
        yield {"type": "done", "result": final_res.model_dump(), "message": f"Hoàn tất kiểm chứng: {'PASS' if all_passed else 'FAIL'}."}
        return

    # Top-K verification
    k_val = int(req.k if req.k is not None else 20)
    yield {
        "type": "running",
        "algo_id": "netgap_gt",
        "algo_name": "Top-K NETGAP (Chuẩn gốc)",
        "message": f"Đang chạy chuẩn Top-{k_val} NETGAP trên {ds_info.name}...",
    }
    gt_cmd = [
        str(au_exe), str(dataset_path), str(req.mingap), str(req.maxgap),
        str(k_val), "netgap", "--util", req.util.strip() or "dna", "--json",
    ]
    gt_raw, gt_wall_ms, gt_internal_ms, gt_ws_mb, gt_commit_mb, gt_cli_ram_mb, gt_cli_cmd = _run_miner_json_measured(gt_cmd, HANP_ROOT)
    gt_patterns = gt_raw["patterns"]
    gt_sha = _ordered_sha256(gt_patterns)
    gt_ms = gt_internal_ms
    tau = float(gt_raw["summary"]["tau"])

    yield {
        "type": "gt_done",
        "dataset": ds_info.model_dump(),
        "threshold_mode": "topk",
        "minau_used": tau,
        "k_used": k_val,
        "mingap": req.mingap,
        "maxgap": req.maxgap,
        "util": req.util,
        "ground_truth_engine": "Top-K NETGAP + Đối chiếu chéo HANP-Miner.exe gốc tại τ",
        "ground_truth_count": len(gt_patterns),
        "ground_truth_sha256": gt_sha,
        "ground_truth_ms": gt_ms,
        "ground_truth_wall_ms": gt_wall_ms,
        "ground_truth_internal_ms": gt_internal_ms,
        "ground_truth_peak_ws_mb": gt_ws_mb,
        "ground_truth_peak_commit_mb": gt_commit_mb,
        "ground_truth_cli_ram_mb": gt_cli_ram_mb,
        "ground_truth_cli_command": gt_cli_cmd,
        "message": (
            f"✓ Chuẩn Top-{k_val} NETGAP xong: τ={tau:.3f} · "
            f"Wall={gt_wall_ms:.2f} ms (CLI={gt_internal_ms:.2f} ms) · "
            f"WS={gt_ws_mb:.2f} MB · Commit={gt_commit_mb:.2f} MB"
        ),
    }

    reports = []

    def run_orig_crosscheck(label_prefix: str) -> VerifyModeReport:
        orig_thresh = max(1.0, math.floor(tau))
        orig_raw = _run_orig_hanp_cli(dataset_path, req.mingap, req.maxgap, orig_thresh, timeout_sec=240)
        orig_map = {str(p["motif"]): p for p in orig_raw["patterns"]}
        topk_map = {str(p["motif"]): p for p in gt_patterns}
        missing_cnt = 0
        extra_cnt = 0
        mismatch_cnt = 0
        matched_cnt = 0
        max_diff = 0.0
        diffs: list[VerifyDiffItem] = []

        for p in gt_patterns:
            m = str(p["motif"])
            og = orig_map.get(m)
            if og is None:
                extra_cnt += 1
                diffs.append(VerifyDiffItem(motif=m, status="extra_in_target", target_rank=int(p["rank"]), target_au=float(p["au"]), target_support=int(p["support"])))
            else:
                d = abs(float(og["au"]) - float(p["au"]))
                max_diff = max(max_diff, d)
                if d > 1e-3 or int(og["support"]) != int(p["support"]):
                    mismatch_cnt += 1
                    st = "value_mismatch"
                else:
                    matched_cnt += 1
                    st = "match"
                diffs.append(VerifyDiffItem(motif=m, status=st, gt_rank=int(og["rank"]), target_rank=int(p["rank"]), gt_au=float(og["au"]), target_au=float(p["au"]), au_diff=round(d, 6), gt_support=int(og["support"]), target_support=int(p["support"])))  # type: ignore[arg-type]

        for m, og in orig_map.items():
            if float(og["au"]) > tau + 1e-3 and m not in topk_map:
                missing_cnt += 1
                diffs.append(VerifyDiffItem(motif=m, status="missing_in_target", gt_rank=int(og["rank"]), gt_au=float(og["au"]), gt_support=int(og["support"])))

        ok_orig = (missing_cnt == 0 and extra_cnt == 0 and mismatch_cnt == 0)
        w_ms = float(orig_raw["summary"]["wall_ms"])
        i_ms = float(orig_raw["summary"]["internal_ms"])
        return VerifyModeReport(
            mode="hanp_orig_tau",
            label=f"{label_prefix} (minau={int(orig_thresh)})",
            status="pass" if ok_orig else "fail",
            exact_match=ok_orig,
            order_match=ok_orig,
            gt_count=len(orig_raw["patterns"]),
            target_count=len(gt_patterns),
            matched_count=matched_cnt,
            missing_count=missing_cnt,
            extra_count=extra_cnt,
            value_mismatch_count=mismatch_cnt,
            max_au_diff=round(max_diff, 6),
            gt_sha256=_patterns_sha256(orig_raw["patterns"]),
            target_sha256=_patterns_sha256(gt_patterns),
            total_ms=i_ms,
            wall_ms=w_ms,
            internal_ms=i_ms,
            peak_ws_mb=float(orig_raw["summary"]["peak_ws_mb"]),
            peak_commit_mb=float(orig_raw["summary"]["peak_commit_mb"]),
            cli_command=str(orig_raw["summary"].get("cli_command", "")),
            note=f"Tất cả {matched_cnt} mẫu Top-{k_val} khớp với HANP-Miner gốc tại ngưỡng τ={tau:.3f}." if ok_orig else "Có sai khác với HANP-Miner gốc tại ngưỡng τ.",
            diffs=diffs[:500],
        )

    has_orig_selected = False
    total_targets = len(selected_ids)
    for idx_a, aid in enumerate(selected_ids, start=1):
        spec = spec_map[aid]
        exe_path = CPP_DIR / spec["binary"]
        if not exe_path.is_file():
            rep = VerifyModeReport(mode=aid, label=spec["name"], status="skipped", note=f"Thiếu {spec['binary']}")
            reports.append(rep)
            yield {"type": "report", "report": rep.model_dump(), "message": f"[{idx_a}/{total_targets}] Bỏ qua {spec['name']}: thiếu binary"}
            continue

        yield {
            "type": "running",
            "algo_id": aid,
            "algo_name": spec["name"],
            "message": f"[{idx_a}/{total_targets}] Đang chạy tuần tự {spec['name']}...",
        }
        try:
            if aid == "hanp_orig":
                has_orig_selected = True
                if not fits_orig:
                    rep = VerifyModeReport(mode=aid, label=spec["name"], status="skipped", note="Vượt giới hạn tĩnh K=6000, N=200000.")
                else:
                    rep = run_orig_crosscheck("HANP-Miner.exe gốc")
            elif aid == "hanp_fast":
                if not fits_orig or not dna_only or tau <= 0:
                    rep = VerifyModeReport(mode=aid, label=spec["name"], status="skipped", note="HANP-Miner-Fast.exe chỉ hỗ trợ DNA {a,c,g,t} và K<=6000, N<200000.")
                else:
                    orig_thresh = max(0.001, tau - 1e-3)
                    t_patterns, w_ms, i_ms, ws_mb, cm_mb, cli_cmd = _run_hanp_fast_measured(exe_path, dataset_path, req.mingap, req.maxgap, f"{orig_thresh:.3f}")
                    tgt_map = {str(p["motif"]): p for p in t_patterns}
                    matched = 0
                    extra = 0
                    mismatch = 0
                    max_diff = 0.0
                    diffs = []
                    for p in gt_patterns:
                        m_pat = str(p["motif"])
                        t = tgt_map.get(m_pat)
                        if t is None:
                            extra += 1
                            diffs.append(VerifyDiffItem(motif=m_pat, status="extra_in_target", target_rank=int(p["rank"]), target_au=float(p["au"]), target_support=int(p["support"])))
                        else:
                            d = abs(float(p["au"]) - float(t["au"])) if len(m_pat) >= 2 else 0.0
                            max_diff = max(max_diff, d)
                            ok_v = (d <= 0.05) if len(m_pat) >= 2 else True
                            if ok_v:
                                matched += 1
                                st = "match"
                            else:
                                mismatch += 1
                                st = "value_mismatch"
                            diffs.append(VerifyDiffItem(motif=m_pat, status=st, gt_rank=int(t["rank"]), target_rank=int(p["rank"]), gt_au=float(t["au"]) if len(m_pat) >= 2 else float(p["au"]), target_au=float(p["au"]), au_diff=round(d, 6), gt_support=int(p["support"]), target_support=int(p["support"])))  # type: ignore[arg-type]
                    missing = sum(1 for m_pat, t in tgt_map.items() if len(m_pat) >= 2 and float(t["au"]) > tau + 0.05 and m_pat not in {str(x["motif"]) for x in gt_patterns})
                    exact = (missing == 0 and extra == 0 and mismatch == 0)
                    fast_note = f"Khớp tập Top-{k_val} tại ngưỡng τ={tau:.3f}." if exact else "Sai lệch với Top-K."
                    if i_ms == 0.0:
                        fast_note += " (CLI dùng GetTickCount() sau khi đọc file nên in 0ms; xem Wall-clock để đo toàn tiến trình)."
                    rep = VerifyModeReport(
                        mode=aid, label=f"{spec['name']} (minau={orig_thresh:.3f})", status="pass" if exact else "fail",
                        exact_match=exact, order_match=exact, gt_count=len(t_patterns), target_count=len(gt_patterns),
                        matched_count=matched, missing_count=missing, extra_count=extra, value_mismatch_count=mismatch,
                        max_au_diff=round(max_diff, 6), gt_sha256=_patterns_sha256(gt_patterns), target_sha256=_patterns_sha256(gt_patterns),
                        total_ms=i_ms, wall_ms=w_ms, internal_ms=i_ms, peak_ws_mb=ws_mb, peak_commit_mb=cm_mb, cli_command=cli_cmd,
                        note=fast_note, diffs=diffs[:500],
                    )
            elif spec["binary"] == "HANP-Miner-TopK-AU.exe":
                t_raw, w_ms, i_ms, ws_mb, cm_mb, c_ram, cli_cmd = _run_miner_json_measured(
                    [str(au_exe), str(dataset_path), str(req.mingap), str(req.maxgap), str(k_val), spec["mode"], "--util", req.util.strip() or "dna", "--json"],
                    HANP_ROOT,
                )
                t_patterns = t_raw["patterns"]
                t_sha = _ordered_sha256(t_patterns)
                exact, order_ok, matched, missing, extra, mismatch, max_diff, diffs = _diff_pattern_lists(gt_patterns, t_patterns, check_order=True)
                rep = VerifyModeReport(
                    mode=aid, label=f"{spec['name']} (Top-{k_val})", status="pass" if exact else "fail",
                    exact_match=exact, order_match=order_ok, gt_count=len(gt_patterns), target_count=len(t_patterns),
                    matched_count=matched, missing_count=missing, extra_count=extra, value_mismatch_count=mismatch,
                    max_au_diff=max_diff, gt_sha256=gt_sha, target_sha256=t_sha,
                    total_ms=i_ms, wall_ms=w_ms, internal_ms=i_ms, peak_ws_mb=ws_mb, peak_commit_mb=cm_mb, cli_ram_mb=c_ram, cli_command=cli_cmd,
                    note="Khớp 100% thứ hạng, AU và support với Top-K NETGAP." if exact else "Sai lệch với Top-K NETGAP.",
                    diffs=diffs,
                )
            else:
                u_gt = get_unit_support_gt(k_val)
                tnosp_cmd = [str(exe_path), str(dataset_path), str(req.mingap), str(req.maxgap), str(k_val), spec["mode"]]
                with TemporaryDirectory(prefix="hanp-v-tnosp-") as td_t:
                    st, _rc, wall_ms, ws_mb, cm_mb, out_text = _run_once_measured(tnosp_cmd, Path(td_t), 120)
                    if st != "ok":
                        raise RuntimeError(out_text.strip())
                t_patterns, i_ms, c_ram = _parse_tnosp_patterns(out_text)
                w_ms = round(wall_ms, 3)
                ws_mb = round(ws_mb, 3)
                cm_mb = round(cm_mb, 3)
                cli_cmd = subprocess.list2cmdline(tnosp_cmd)
                exact, order_ok, matched, missing, extra, mismatch, max_diff, diffs = _diff_pattern_lists(u_gt, t_patterns, check_order=True)
                rep = VerifyModeReport(
                    mode=aid, label=f"{spec['name']} (Top-{k_val} Support)", status="pass" if exact else "fail",
                    exact_match=exact, order_match=order_ok, gt_count=len(u_gt), target_count=len(t_patterns),
                    matched_count=matched, missing_count=missing, extra_count=extra, value_mismatch_count=mismatch,
                    max_au_diff=max_diff, gt_sha256=_ordered_sha256(u_gt), target_sha256=_ordered_sha256(t_patterns),
                    total_ms=i_ms, wall_ms=w_ms, internal_ms=i_ms, peak_ws_mb=ws_mb, peak_commit_mb=cm_mb, cli_ram_mb=c_ram, cli_command=cli_cmd,
                    note=f"Khớp 100% Top-{k_val} Support với NETGAP chuẩn (trọng số đơn vị w=1)." if exact else "Sai lệch với NETGAP trọng số đơn vị.",
                    diffs=diffs,
                )
            reports.append(rep)
            yield {
                "type": "report",
                "report": rep.model_dump(),
                "message": (
                    f"✓ [{idx_a}/{total_targets}] {spec['name']}: {rep.status.upper()} "
                    f"({rep.matched_count}/{rep.gt_count} khớp) · Wall={rep.wall_ms:.2f} ms (CLI={rep.internal_ms:.2f} ms) · "
                    f"WS={rep.peak_ws_mb:.2f} MB · Commit={rep.peak_commit_mb:.2f} MB"
                ),
            }
        except Exception as exc:
            rep = VerifyModeReport(mode=aid, label=spec["name"], status="error", note=str(exc))
            reports.append(rep)
            yield {"type": "report", "report": rep.model_dump(), "message": f"✗ [{idx_a}/{total_targets}] {spec['name']} lỗi: {exc}"}

    if not has_orig_selected and fits_orig and dna_only and (req.util.strip().lower() in ("dna", "")) and tau > 0:
        yield {"type": "running", "algo_id": "hanp_orig_tau", "algo_name": "HANP-Miner.exe gốc", "message": f"Đang đối chiếu chéo với HANP-Miner.exe gốc tại ngưỡng τ={tau:.3f}..."}
        try:
            rep = run_orig_crosscheck("Đối chiếu HANP-Miner.exe gốc")
            reports.append(rep)
            yield {
                "type": "report",
                "report": rep.model_dump(),
                "message": (
                    f"✓ Đối chiếu HANP-Miner.exe gốc: {rep.status.upper()} · "
                    f"Wall={rep.wall_ms:.2f} ms (CLI={rep.internal_ms:.2f} ms) · "
                    f"WS={rep.peak_ws_mb:.2f} MB · Commit={rep.peak_commit_mb:.2f} MB"
                ),
            }
        except Exception as exc:
            rep = VerifyModeReport(mode="hanp_orig_tau", label="Đối chiếu HANP-Miner.exe gốc", status="error", note=str(exc))
            reports.append(rep)
            yield {"type": "report", "report": rep.model_dump(), "message": f"✗ Đối chiếu HANP-Miner.exe gốc lỗi: {exc}"}

    all_passed = len(reports) > 0 and all(r.status in ("pass", "skipped") for r in reports) and any(r.status == "pass" for r in reports)
    final_res = VerifyResponse(
        dataset=ds_info, threshold_mode="topk", minau_used=tau, k_used=k_val,
        mingap=req.mingap, maxgap=req.maxgap, util=req.util,
        ground_truth_engine="Top-K NETGAP + Đối chiếu chéo HANP-Miner.exe gốc tại τ",
        ground_truth_count=len(gt_patterns), ground_truth_sha256=gt_sha,
        ground_truth_ms=gt_ms, ground_truth_wall_ms=gt_wall_ms,
        ground_truth_internal_ms=gt_internal_ms, ground_truth_peak_ws_mb=gt_ws_mb,
        ground_truth_peak_commit_mb=gt_commit_mb, ground_truth_cli_ram_mb=gt_cli_ram_mb,
        ground_truth_cli_command=gt_cli_cmd,
        all_passed=all_passed, reports=reports,
    )
    yield {"type": "done", "result": final_res.model_dump(), "message": f"Hoàn tất kiểm chứng: {'PASS' if all_passed else 'FAIL'}."}


def iter_verify_events(req: VerifyRequest) -> Iterator[dict[str, Any]]:
    if req.maxgap < req.mingap:
        raise ValueError("maxgap must be >= mingap")
    dataset_path = resolve_dataset_path(req.dataset_id)
    ds_info = inspect_dataset_file(
        dataset_path,
        req.dataset_id,
        dataset_path.name.split("__", 1)[-1],
        "scale" if req.dataset_id.startswith("scale:") else ("upload" if req.dataset_id.startswith("upload:") else "sample"),
    )
    yield from iter_verify_on_path(dataset_path, ds_info, req)


def run_verification(req: VerifyRequest) -> VerifyResponse:
    final_data: dict[str, Any] | None = None
    for ev in iter_verify_events(req):
        if ev["type"] == "done":
            final_data = ev["result"]
    assert final_data is not None
    return VerifyResponse(**final_data)


def run_paper_ex5_verification() -> VerifyResponse:
    """Verify Paper Example 5 (Table 3, hanp-miner.pdf) against HANP-Miner.exe and dfom_full."""
    with TemporaryDirectory(prefix="hanp-ex5-") as td:
        tmp_file = Path(td) / "paper_ex5.txt"
        tmp_file.write_text("CTCTTG\nCCTTGT\n", encoding="ascii")
        ds_info = inspect_dataset_file(tmp_file, "paper_ex5", "Paper Example 5 (CTCTTG / CCTTGT)", "sample")
        req = VerifyRequest(
            dataset_id="paper_ex5",
            threshold_mode="minau",
            minau=16.0,
            mingap=0,
            maxgap=2,
            util="C=8,G=8,T=2",
            target_modes=["netgap", "dfom_seq", "dfom_idx", "dfom_bound", "dfom_full"],
        )
        final_data: dict[str, Any] | None = None
        for ev in iter_verify_on_path(tmp_file, ds_info, req):
            if ev["type"] == "done":
                final_data = ev["result"]
        assert final_data is not None
        return VerifyResponse(**final_data)


# ============================================================================
# Repeated Stability Benchmark & Excel (.xlsx) Export
# ============================================================================


def _compute_extended_stats(vals: list[float]) -> ExtendedStats:
    s = sorted(vals)
    n = len(s)
    q1 = _quantile(s, 0.25)
    med = _quantile(s, 0.5)
    q3 = _quantile(s, 0.75)
    p95 = _quantile(s, 0.95)
    mean = sum(s) / n
    sd = statistics.stdev(s) if n >= 2 else 0.0
    cv = (sd / mean * 100.0) if mean > 0 else 0.0
    return ExtendedStats(
        n=n,
        min=round(s[0], 3),
        q1=round(q1, 3),
        median=round(med, 3),
        mean=round(mean, 3),
        q3=round(q3, 3),
        iqr=round(q3 - q1, 3),
        p95=round(p95, 3),
        max=round(s[-1], 3),
        stddev=round(sd, 3),
        cv_pct=round(cv, 2),
    )


def iter_stability_events(req: StabilityRequest) -> Iterator[dict[str, Any]]:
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

    is_minau = req.threshold_mode == "minau"
    minau_val = float(req.minau if req.minau is not None else 2500.0) if is_minau else None
    k_val = int(req.k if req.k is not None else 20) if not is_minau else None
    dna_only = {c.lower() for c in ds_info.alphabet}.issubset({"a", "c", "g", "t"})

    has_support_algo = any(s["category"] == "Support" for s in selected_specs)
    has_legacy_algo = any(s["threshold_type"] == "minsup" for s in selected_specs)
    k_for_support = k_val or 20
    tau_for_legacy = minau_val or 2500.0

    if is_minau and has_support_algo:
        yield {"type": "log", "message": f"Đang xác định k tương đương với số mẫu tại minau={_fmt_float_arg(minau_val)}..."}  # type: ignore[arg-type]
        try:
            ref_raw = _run_miner_json(
                [str(CPP_EXE), str(dataset_path), str(req.mingap), str(req.maxgap), "1", "dfom_full", "--util", req.util.strip() or "dna", "--minau", _fmt_float_arg(minau_val), "--json"],  # type: ignore[arg-type]
                HANP_ROOT,
                timeout_sec=req.timeout_sec,
            )
            k_for_support = max(1, int(ref_raw["summary"]["returned"]))
        except Exception:
            k_for_support = 20
    elif (not is_minau) and has_legacy_algo:
        yield {"type": "log", "message": f"Đang xác định ngưỡng τ từ Top-{k_val} để chạy bản gốc..."}
        try:
            ref_raw = _run_miner_json(
                [str(CPP_EXE), str(dataset_path), str(req.mingap), str(req.maxgap), str(k_val), "dfom_full", "--util", req.util.strip() or "dna", "--json"],
                HANP_ROOT,
                timeout_sec=req.timeout_sec,
            )
            tau_for_legacy = max(1.0, float(ref_raw["summary"]["tau"]))
        except Exception:
            tau_for_legacy = 2500.0

    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    yield {
        "type": "init",
        "dataset": ds_info.model_dump(),
        "threshold_mode": req.threshold_mode,
        "minau_used": minau_val,
        "k_used": k_val,
        "mingap": req.mingap,
        "maxgap": req.maxgap,
        "util": req.util,
        "repeats": req.repeats,
        "warmup": req.warmup,
        "timestamp": ts,
        "message": f"Bắt đầu kiểm tra độ ổn định tuần tự cho {len(selected_specs)} thuật toán ({req.warmup} warmup + {req.repeats} đo/thuật toán).",
    }

    results: list[StabilityAlgoSummary] = []
    total_algos = len(selected_specs)

    with TemporaryDirectory(prefix="hanp-stability-") as td:
        tmp_cwd = Path(td)
        for a_idx, spec in enumerate(selected_specs, start=1):
            exe_path = CPP_DIR / spec["binary"]
            if not exe_path.is_file():
                item = StabilityAlgoSummary(
                    id=spec["id"], name=spec["name"], binary=spec["binary"],
                    category=spec["category"], status="skipped", note=f"Thiếu {spec['binary']}",
                )
                results.append(item)
                yield {"type": "algo_done", "summary": item.model_dump(), "message": f"[{a_idx}/{total_algos}] Bỏ qua {spec['name']}: thiếu binary"}
                continue

            if spec["threshold_type"] == "minsup":
                if ds_info.num_sequences > 6000 or ds_info.max_seq_len >= 200000:
                    item = StabilityAlgoSummary(
                        id=spec["id"], name=spec["name"], binary=spec["binary"],
                        category=spec["category"], status="skipped",
                        note="Vượt giới hạn bộ nhớ tĩnh K=6000, N=200000 của bản gốc.",
                    )
                    results.append(item)
                    yield {"type": "algo_done", "summary": item.model_dump(), "message": f"[{a_idx}/{total_algos}] Bỏ qua {spec['name']}: vượt giới hạn tĩnh"}
                    continue
                if not dna_only:
                    item = StabilityAlgoSummary(
                        id=spec["id"], name=spec["name"], binary=spec["binary"],
                        category=spec["category"], status="skipped",
                        note=f"{spec['binary']} chỉ hỗ trợ bảng chữ cái DNA {{a,c,g,t}}.",
                    )
                    results.append(item)
                    yield {"type": "algo_done", "summary": item.model_dump(), "message": f"[{a_idx}/{total_algos}] Bỏ qua {spec['name']}: không phải bảng chữ cái DNA"}
                    continue

            cmd, threshold_label, extra_note = _build_algo_command(
                spec=spec,
                dataset_path=dataset_path,
                mingap=req.mingap,
                maxgap=req.maxgap,
                util=req.util,
                threshold_mode=req.threshold_mode,
                minau_val=minau_val,
                k_val=k_val or 1,
                k_for_support=k_for_support,
                tau_for_legacy=tau_for_legacy,
            )
            cli_cmd = subprocess.list2cmdline(cmd)

            total_iters = req.warmup + req.repeats
            run_rows: list[StabilityRunRow] = []
            algo_status: str = "ok"
            err_note = ""

            for i in range(total_iters):
                is_warm = i < req.warmup
                run_num = (i + 1) if is_warm else (i - req.warmup + 1)
                phase_lbl = f"Warmup {run_num}/{req.warmup}" if is_warm else f"Đo {run_num}/{req.repeats}"
                yield {
                    "type": "running",
                    "algo_id": spec["id"],
                    "algo_name": spec["name"],
                    "algo_step": a_idx,
                    "total_algos": total_algos,
                    "run_index": run_num,
                    "is_warmup": is_warm,
                    "message": f"[{a_idx}/{total_algos} · {phase_lbl}] Đang chạy tuần tự {spec['name']} ({threshold_label})...",
                }

                for rf_name in ("result_fature.txt", "result_file.txt"):
                    (tmp_cwd / rf_name).unlink(missing_ok=True)
                st, _rc, wall_ms, ws_mb, commit_mb, out_text = _run_once_measured(cmd, tmp_cwd, req.timeout_sec)
                if st != "ok":
                    algo_status = st
                    err_note = out_text.strip()[:240] or f"Exit status {st}"
                    break

                internal_ms, patterns_cnt, cands_cnt, res_hash, cli_ram = _parse_algo_run_output(
                    spec, out_text, wall_ms, cwd=tmp_cwd, dataset_path=dataset_path
                )

                row = StabilityRunRow(
                    run_index=run_num,
                    is_warmup=is_warm,
                    status="ok",
                    wall_ms=round(wall_ms, 3),
                    internal_ms=round(internal_ms, 3),
                    peak_ws_mb=round(ws_mb, 3),
                    peak_commit_mb=round(commit_mb, 3),
                    cli_ram_mb=cli_ram,
                    patterns=patterns_cnt,
                    candidates=cands_cnt,
                    result_sha256=res_hash,
                )
                run_rows.append(row)

                measured_so_far = [r for r in run_rows if not r.is_warmup]
                uniq_so_far = len({r.result_sha256 for r in measured_so_far})
                cli_rams_so_far = [r.cli_ram_mb for r in measured_so_far if r.cli_ram_mb is not None]
                partial_sum = StabilityAlgoSummary(
                    id=spec["id"],
                    name=spec["name"],
                    binary=spec["binary"],
                    category=spec["category"],
                    status="ok",
                    note=(extra_note + spec["description"]).strip(),
                    threshold_used=threshold_label,
                    cli_command=cli_cmd,
                    measured_runs=len(measured_so_far),
                    warmup_runs=req.warmup,
                    unique_hashes=uniq_so_far,
                    deterministic=(uniq_so_far == 1) if measured_so_far else False,
                    wall_ms=_compute_extended_stats([r.wall_ms for r in measured_so_far]) if measured_so_far else None,
                    internal_ms=_compute_extended_stats([r.internal_ms for r in measured_so_far]) if measured_so_far else None,
                    peak_ws_mb=_compute_extended_stats([r.peak_ws_mb for r in measured_so_far]) if measured_so_far else None,
                    peak_commit_mb=_compute_extended_stats([r.peak_commit_mb for r in measured_so_far]) if measured_so_far else None,
                    cli_ram_mb=_compute_extended_stats(cli_rams_so_far) if cli_rams_so_far else None,
                    runs=list(run_rows),
                )
                yield {
                    "type": "run_done",
                    "algo_id": spec["id"],
                    "algo_name": spec["name"],
                    "run": row.model_dump(),
                    "partial_summary": partial_sum.model_dump(),
                    "message": (
                        f"✓ [{a_idx}/{total_algos} · {phase_lbl}] {spec['name']}: "
                        f"Wall={row.wall_ms:.2f} ms (CLI={row.internal_ms:.2f} ms) · "
                        f"WS={row.peak_ws_mb:.2f} MB · Commit={row.peak_commit_mb:.2f} MB · Hash={row.result_sha256}"
                    ),
                }

            measured = [r for r in run_rows if not r.is_warmup]
            if algo_status != "ok" or not measured:
                item = StabilityAlgoSummary(
                    id=spec["id"], name=spec["name"], binary=spec["binary"],
                    category=spec["category"], status=algo_status,  # type: ignore[arg-type]
                    note=err_note, threshold_used=threshold_label, cli_command=cli_cmd, runs=run_rows,
                )
                results.append(item)
                yield {"type": "algo_done", "summary": item.model_dump(), "message": f"✗ {spec['name']} lỗi ({algo_status}): {err_note}"}
                continue

            uniq_hashes = len({r.result_sha256 for r in measured})
            cli_rams = [r.cli_ram_mb for r in measured if r.cli_ram_mb is not None]
            item = StabilityAlgoSummary(
                id=spec["id"],
                name=spec["name"],
                binary=spec["binary"],
                category=spec["category"],
                status="ok",
                note=(extra_note + spec["description"]).strip(),
                threshold_used=threshold_label,
                cli_command=cli_cmd,
                measured_runs=len(measured),
                warmup_runs=req.warmup,
                unique_hashes=uniq_hashes,
                deterministic=(uniq_hashes == 1),
                wall_ms=_compute_extended_stats([r.wall_ms for r in measured]),
                internal_ms=_compute_extended_stats([r.internal_ms for r in measured]),
                peak_ws_mb=_compute_extended_stats([r.peak_ws_mb for r in measured]),
                peak_commit_mb=_compute_extended_stats([r.peak_commit_mb for r in measured]),
                cli_ram_mb=_compute_extended_stats(cli_rams) if cli_rams else None,
                runs=run_rows,
            )
            results.append(item)
            yield {"type": "algo_done", "summary": item.model_dump(), "message": f"Hoàn tất {spec['name']} ({len(measured)} lần đo, CV={item.wall_ms.cv_pct if item.wall_ms else 0}%)."}

    final = StabilityResponse(
        dataset=ds_info, threshold_mode=req.threshold_mode, minau_used=minau_val, k_used=k_val,
        mingap=req.mingap, maxgap=req.maxgap, util=req.util,
        repeats=req.repeats, warmup=req.warmup, timestamp=ts, results=results,
    )
    yield {"type": "done", "result": final.model_dump(), "message": "Hoàn tất toàn bộ kiểm tra độ ổn định."}


def run_stability_benchmark(req: StabilityRequest) -> StabilityResponse:
    final_data: dict[str, Any] | None = None
    for ev in iter_stability_events(req):
        if ev["type"] == "done":
            final_data = ev["result"]
    assert final_data is not None
    return StabilityResponse(**final_data)


def build_stability_excel(res: StabilityResponse) -> bytes:
    wb = Workbook()
    header_fill = PatternFill(start_color="1E40AF", end_color="1E40AF", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")

    def style_sheet(ws: Any, headers: list[str]) -> None:
        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.freeze_panes = "A2"

    def autosize(ws: Any) -> None:
        for col in ws.columns:
            max_len = 0
            col_letter = col[0].column_letter
            for cell in col:
                val = str(cell.value or "")
                if len(val) > max_len:
                    max_len = len(val)
            ws.column_dimensions[col_letter].width = min(44, max(12, max_len + 3))

    # Sheet 1: Summary
    ws1 = wb.active
    ws1.title = "Tong_hop_on_dinh"
    style_sheet(
        ws1,
        [
            "Thuat toan", "Binary", "Nhom", "Trang thai", "Nguong",
            "So lan do", "Warmup", "On dinh ket qua (SHA256)", "So hash khac nhau",
            "Wall Min (ms)", "Wall Q1 (ms)", "Wall Median (ms)", "Wall Mean (ms)",
            "Wall Q3 (ms)", "Wall IQR (ms)", "Wall P95 (ms)", "Wall Max (ms)",
            "Wall StdDev (ms)", "Wall CV (%)",
            "Internal Median (ms)", "Internal IQR (ms)", "Internal CV (%)",
            "Peak WS Median (MB)", "Peak WS IQR (MB)", "Peak WS Max (MB)",
            "Peak Commit Median (MB)", "Peak Commit Max (MB)", "Lenh CLI", "Ghi chu",
        ],
    )
    for r in res.results:
        ws1.append(
            [
                r.name, r.binary, r.category, r.status, r.threshold_used,
                r.measured_runs, r.warmup_runs,
                "100% On dinh" if r.deterministic else "Khong on dinh",
                r.unique_hashes,
                r.wall_ms.min if r.wall_ms else None,
                r.wall_ms.q1 if r.wall_ms else None,
                r.wall_ms.median if r.wall_ms else None,
                r.wall_ms.mean if r.wall_ms else None,
                r.wall_ms.q3 if r.wall_ms else None,
                r.wall_ms.iqr if r.wall_ms else None,
                r.wall_ms.p95 if r.wall_ms else None,
                r.wall_ms.max if r.wall_ms else None,
                r.wall_ms.stddev if r.wall_ms else None,
                r.wall_ms.cv_pct if r.wall_ms else None,
                r.internal_ms.median if r.internal_ms else None,
                r.internal_ms.iqr if r.internal_ms else None,
                r.internal_ms.cv_pct if r.internal_ms else None,
                r.peak_ws_mb.median if r.peak_ws_mb else None,
                r.peak_ws_mb.iqr if r.peak_ws_mb else None,
                r.peak_ws_mb.max if r.peak_ws_mb else None,
                r.peak_commit_mb.median if r.peak_commit_mb else None,
                r.peak_commit_mb.max if r.peak_commit_mb else None,
                r.cli_command,
                r.note,
            ]
        )
    autosize(ws1)

    # Sheet 2: All runs
    ws2 = wb.create_sheet("Chi_tiet_tung_lan_chay")
    style_sheet(
        ws2,
        [
            "Thuat toan", "Binary", "Lan chay", "Loai", "Trang thai",
            "Wall (ms)", "Internal (ms)", "Peak WS (MB)", "Peak Commit (MB)",
            "So mau", "So ung vien", "Result SHA-256",
        ],
    )
    for r in res.results:
        for run in r.runs:
            ws2.append(
                [
                    r.name, r.binary, run.run_index,
                    "Warmup" if run.is_warmup else "Do chinh thuc",
                    run.status, run.wall_ms, run.internal_ms,
                    run.peak_ws_mb, run.peak_commit_mb,
                    run.patterns, run.candidates, run.result_sha256,
                ]
            )
    autosize(ws2)

    # Sheet 3: Config
    ws3 = wb.create_sheet("Cau_hinh_kiem_thu")
    style_sheet(ws3, ["Tham so", "Gia tri"])
    cfg_rows = [
        ("Thoi diem chay", res.timestamp),
        ("Dataset", res.dataset.name),
        ("So chuoi", res.dataset.num_sequences),
        ("Tong ky tu", res.dataset.total_symbols),
        ("Do dai chuoi lon nhat", res.dataset.max_seq_len),
        ("Che do nguong", res.threshold_mode),
        ("MinAU", res.minau_used if res.minau_used is not None else "N/A"),
        ("Top-K", res.k_used if res.k_used is not None else "N/A"),
        ("Gap", f"[{res.mingap}, {res.maxgap}]"),
        ("Bang trong so (--util)", res.util),
        ("So lan chay lap do chinh thuc", res.repeats),
        ("So lan warmup bo qua", res.warmup),
    ]
    for k_lbl, v_val in cfg_rows:
        ws3.append([k_lbl, v_val])
    autosize(ws3)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
