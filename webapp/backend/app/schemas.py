from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


RunModeType = Literal["dfom_full", "dfom_bound", "dfom_idx", "dfom_seq", "netgap"]


class DatasetInfo(BaseModel):
    id: str
    name: str
    source: Literal["sample", "scale", "upload"]
    num_sequences: int
    total_symbols: int
    max_seq_len: int
    alphabet: list[str]
    suggested_util: str


class MineRequest(BaseModel):
    dataset_id: str = Field(..., description="Sample filename (e.g. DNA1.txt) or uploaded dataset id")
    threshold_mode: Literal["minau", "topk"] | None = None
    minau: float | None = Field(None, gt=0)
    k: int | None = Field(None, ge=1, le=5000)
    mingap: int = Field(0, ge=0, le=1000)
    maxgap: int = Field(3, ge=0, le=1000)
    mode: RunModeType = "dfom_full"
    engine: Literal["topk_au", "hanp_orig"] = "topk_au"
    util: str = Field("dna", description="Preset (dna|sales|protein) or custom key=val pairs")


class PatternResult(BaseModel):
    rank: int
    motif: str
    au: float
    au_display: float
    support: int
    length: int


class MiningSummary(BaseModel):
    mode: str
    util: str
    tau: float
    total_ms: float
    wall_ms: float = 0.0
    internal_ms: float = 0.0
    read_ms: float
    index_ms: float
    intersect_ms: float
    peak_ram_mb: float
    peak_ws_mb: float = 0.0
    peak_commit_mb: float = 0.0
    cli_ram_mb: float | None = None
    cli_command: str = ""
    cands: int
    pruned_global: int
    pruned_seq: int
    early_stops: int
    seq_calls: int
    pos_checks: int
    returned: int


class MiningConfig(BaseModel):
    dataset_id: str
    file: str
    mingap: int
    maxgap: int
    threshold_mode: Literal["minau", "topk"] = "minau"
    minau: float | None = None
    k: int | None = None
    engine: str = "topk_au"
    mode: str
    util: str
    max_util: float
    num_sequences: int
    max_seq_len: int


class MineResponse(BaseModel):
    config: MiningConfig
    summary: MiningSummary
    patterns: list[PatternResult]


class TraceRequest(BaseModel):
    dataset_id: str
    motif: str = Field(..., min_length=1, max_length=200)
    mingap: int = Field(0, ge=0, le=1000)
    maxgap: int = Field(3, ge=0, le=1000)
    util: str = "dna"
    seq_index: int = Field(-1, ge=-1)
    max_nodes: int = Field(250, ge=20, le=2000)
    focus_pos: int = Field(-1, ge=-1)
    focus_occ: int = Field(-1, ge=-1)


class SequenceSupportInfo(BaseModel):
    seq_index: int
    length: int
    support: int


class NettreeNode(BaseModel):
    id: str
    level: int
    index: int
    pos: int
    char: str
    used: bool
    is_counted: bool
    occ_index: int


class NettreeEdge(BaseModel):
    source: str
    target: str
    gap: int
    is_counted: bool
    occ_index: int


class MotifOccurrence(BaseModel):
    occ_index: int
    positions: list[int]
    node_ids: list[str]
    symbols: list[str]
    gaps: list[int]


class TraceResponse(BaseModel):
    dataset_id: str
    motif: str
    mingap: int
    maxgap: int
    seq_index: int
    sequence_length: int
    num_sequences: int
    sequence: str
    support: int
    total_support: int
    total_nodes: int
    total_edges: int
    shown_nodes: int
    shown_edges: int
    truncated: bool
    max_nodes: int
    focus_pos: int
    focus_occ: int = -1
    sequence_supports: list[SequenceSupportInfo]
    nodes: list[NettreeNode]
    edges: list[NettreeEdge]
    total_occurrences: int
    occurrences: list[MotifOccurrence]


class BenchmarkRow(BaseModel):
    dataset: str
    gap: str
    k: int | None = None
    minau: float | None = None
    param_label: str = ""
    mode: str
    total_ms: float
    peak_ram_mb: float | None = None
    index_ms: float = 0.0
    intersect_ms: float = 0.0
    cands: int = 0
    pruned_global: int = 0
    pruned_seq: int = 0
    early_stops: int = 0
    seq_calls: int = 0
    pos_checks: int = 0


class BenchmarkSummaryResponse(BaseModel):
    filename: str
    rows: list[BenchmarkRow]
    datasets: list[str]
    gaps: list[str]
    ks: list[int]
    params: list[str] = Field(default_factory=list)
    modes: list[str]
    has_repeats: bool
    has_ram_data: bool = True
    missing_ram_rows: int = 0


class AlgorithmInfo(BaseModel):
    id: str
    name: str
    binary: str
    mode: str | None = None
    category: Literal["AU", "Support"]
    threshold_type: Literal["minsup", "topk"]
    description: str
    available: bool


class CompareRequest(BaseModel):
    dataset_id: str
    threshold_mode: Literal["minau", "topk"] = "topk"
    minau: float | None = Field(None, gt=0)
    k: int = Field(20, ge=1, le=5000)
    mingap: int = Field(0, ge=0, le=1000)
    maxgap: int = Field(3, ge=0, le=1000)
    util: str = "dna"
    algorithms: list[str] = Field(
        default_factory=lambda: [
            "hanp_orig",
            "hanp_fast",
            "topk_au_netgap",
            "topk_au_dfom",
            "tnosp_full",
            "lowram_full",
        ]
    )
    repeats: int = Field(1, ge=1, le=20)
    warmup: int = Field(0, ge=0, le=5)
    minsup_override: float | None = Field(None, gt=0)
    timeout_sec: int = Field(60, ge=5, le=240)


class MetricStats(BaseModel):
    median: float
    q1: float
    q3: float
    iqr: float
    min: float
    max: float


class CompareRunSample(BaseModel):
    run_index: int
    is_warmup: bool = False
    wall_ms: float
    internal_ms: float
    peak_ws_mb: float
    peak_commit_mb: float
    cli_ram_mb: float | None = None
    patterns: int
    candidates: int
    result_sha256: str = ""


class CompareAlgorithmResult(BaseModel):
    id: str
    name: str
    binary: str
    category: Literal["AU", "Support"]
    status: Literal["ok", "skipped", "timeout", "error"]
    note: str = ""
    threshold_used: str = ""
    cli_command: str = ""
    repeats: int = 0
    warmup_runs: int = 0
    wall_ms: MetricStats | None = None
    internal_ms: MetricStats | None = None
    peak_ws_mb: MetricStats | None = None
    peak_commit_mb: MetricStats | None = None
    cli_ram_mb: MetricStats | None = None
    patterns_returned: int = 0
    candidates: int = 0
    runs: list[CompareRunSample] = Field(default_factory=list)


class CompareResponse(BaseModel):
    dataset: DatasetInfo
    threshold_mode: Literal["minau", "topk"] = "topk"
    minau_used: float | None = None
    k: int
    mingap: int
    maxgap: int
    util: str
    repeats: int
    warmup: int = 0
    derived_tau: float | None = None
    minsup_used: float | None = None
    results: list[CompareAlgorithmResult]


# ============================================================================
# Equivalence Verification against Original HANP-Miner Problem
# ============================================================================


class VerifyRequest(BaseModel):
    dataset_id: str
    threshold_mode: Literal["minau", "topk"] = "minau"
    minau: float | None = Field(None, gt=0)
    k: int | None = Field(None, ge=1, le=5000)
    mingap: int = Field(0, ge=0, le=1000)
    maxgap: int = Field(3, ge=0, le=1000)
    util: str = "dna"
    algorithms: list[str] | None = None
    target_modes: list[str] = Field(
        default_factory=lambda: ["dfom_full", "dfom_bound", "dfom_idx", "dfom_seq", "netgap"]
    )


class VerifyDiffItem(BaseModel):
    motif: str
    status: Literal["match", "value_mismatch", "missing_in_target", "extra_in_target"]
    gt_rank: int | None = None
    target_rank: int | None = None
    gt_au: float | None = None
    target_au: float | None = None
    au_diff: float | None = None
    gt_support: int | None = None
    target_support: int | None = None


class VerifyModeReport(BaseModel):
    mode: str
    label: str
    status: Literal["pass", "fail", "skipped", "error"]
    exact_match: bool = False
    order_match: bool = False
    gt_count: int = 0
    target_count: int = 0
    matched_count: int = 0
    missing_count: int = 0
    extra_count: int = 0
    value_mismatch_count: int = 0
    max_au_diff: float = 0.0
    gt_sha256: str = ""
    target_sha256: str = ""
    total_ms: float = 0.0
    wall_ms: float = 0.0
    internal_ms: float = 0.0
    peak_ws_mb: float = 0.0
    peak_commit_mb: float = 0.0
    cli_ram_mb: float | None = None
    cli_command: str = ""
    note: str = ""
    diffs: list[VerifyDiffItem] = Field(default_factory=list)


class VerifyResponse(BaseModel):
    dataset: DatasetInfo
    threshold_mode: Literal["minau", "topk"]
    minau_used: float | None = None
    k_used: int | None = None
    mingap: int
    maxgap: int
    util: str
    ground_truth_engine: str
    ground_truth_count: int
    ground_truth_sha256: str
    ground_truth_ms: float
    ground_truth_wall_ms: float = 0.0
    ground_truth_internal_ms: float = 0.0
    ground_truth_peak_ws_mb: float = 0.0
    ground_truth_peak_commit_mb: float = 0.0
    ground_truth_cli_ram_mb: float | None = None
    ground_truth_cli_command: str = ""
    all_passed: bool
    reports: list[VerifyModeReport]


# ============================================================================
# Repeated Stability Benchmark & Excel Export
# ============================================================================


class StabilityRequest(BaseModel):
    dataset_id: str
    threshold_mode: Literal["minau", "topk"] = "minau"
    minau: float | None = Field(None, gt=0)
    k: int | None = Field(None, ge=1, le=5000)
    mingap: int = Field(0, ge=0, le=1000)
    maxgap: int = Field(3, ge=0, le=1000)
    util: str = "dna"
    algorithms: list[str] = Field(
        default_factory=lambda: ["hanp_orig", "topk_au_netgap", "topk_au_dfom"]
    )
    repeats: int = Field(10, ge=2, le=50)
    warmup: int = Field(1, ge=0, le=5)
    timeout_sec: int = Field(60, ge=5, le=240)


class ExtendedStats(BaseModel):
    n: int
    min: float
    q1: float
    median: float
    mean: float
    q3: float
    iqr: float
    p95: float
    max: float
    stddev: float
    cv_pct: float


class StabilityRunRow(BaseModel):
    run_index: int
    is_warmup: bool
    status: str
    wall_ms: float
    internal_ms: float
    peak_ws_mb: float
    peak_commit_mb: float
    cli_ram_mb: float | None = None
    patterns: int
    candidates: int
    result_sha256: str


class StabilityAlgoSummary(BaseModel):
    id: str
    name: str
    binary: str
    category: Literal["AU", "Support"]
    status: Literal["ok", "skipped", "timeout", "error"]
    note: str = ""
    threshold_used: str = ""
    cli_command: str = ""
    measured_runs: int = 0
    warmup_runs: int = 0
    unique_hashes: int = 0
    deterministic: bool = False
    wall_ms: ExtendedStats | None = None
    internal_ms: ExtendedStats | None = None
    peak_ws_mb: ExtendedStats | None = None
    peak_commit_mb: ExtendedStats | None = None
    cli_ram_mb: ExtendedStats | None = None
    runs: list[StabilityRunRow] = Field(default_factory=list)


class StabilityResponse(BaseModel):
    dataset: DatasetInfo
    threshold_mode: Literal["minau", "topk"]
    minau_used: float | None = None
    k_used: int | None = None
    mingap: int
    maxgap: int
    util: str
    repeats: int
    warmup: int
    timestamp: str
    results: list[StabilityAlgoSummary]
