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
    k: int = Field(20, ge=1, le=5000)
    mingap: int = Field(0, ge=0, le=1000)
    maxgap: int = Field(3, ge=0, le=1000)
    mode: RunModeType = "dfom_full"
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
    read_ms: float
    index_ms: float
    intersect_ms: float
    peak_ram_mb: float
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
    k: int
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
    sequence_supports: list[SequenceSupportInfo]
    nodes: list[NettreeNode]
    edges: list[NettreeEdge]
    total_occurrences: int
    occurrences: list[MotifOccurrence]


class BenchmarkRow(BaseModel):
    dataset: str
    gap: str
    k: int
    mode: str
    total_ms: float
    peak_ram_mb: float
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
    modes: list[str]
    has_repeats: bool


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
    repeats: int = Field(1, ge=1, le=5)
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
    wall_ms: float
    internal_ms: float
    peak_ws_mb: float
    peak_commit_mb: float
    patterns: int
    candidates: int


class CompareAlgorithmResult(BaseModel):
    id: str
    name: str
    binary: str
    category: Literal["AU", "Support"]
    status: Literal["ok", "skipped", "timeout", "error"]
    note: str = ""
    threshold_used: str = ""
    repeats: int = 0
    wall_ms: MetricStats | None = None
    internal_ms: MetricStats | None = None
    peak_ws_mb: MetricStats | None = None
    peak_commit_mb: MetricStats | None = None
    patterns_returned: int = 0
    candidates: int = 0
    runs: list[CompareRunSample] = Field(default_factory=list)


class CompareResponse(BaseModel):
    dataset: DatasetInfo
    k: int
    mingap: int
    maxgap: int
    util: str
    repeats: int
    derived_tau: float | None = None
    minsup_used: float | None = None
    results: list[CompareAlgorithmResult]
