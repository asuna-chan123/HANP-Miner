from __future__ import annotations

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from .hanp_runner import (
    DEFAULT_BENCHMARK_CSV,
    ensure_miner_binary,
    list_algorithms,
    list_sample_datasets,
    parse_benchmark_csv,
    run_algorithm_comparison,
    run_mining,
    run_trace,
    save_uploaded_dataset,
)
from .schemas import (
    AlgorithmInfo,
    BenchmarkSummaryResponse,
    CompareRequest,
    CompareResponse,
    DatasetInfo,
    MineRequest,
    MineResponse,
    TraceRequest,
    TraceResponse,
)

app = FastAPI(
    title="HANP-Miner Visualization API",
    version="1.0.0",
    description="FastAPI backend wrapping HANP-Miner C++ for Top-K AU mining, NETGAP Nettree tracing, and benchmark analysis.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, object]:
    exe = ensure_miner_binary()
    datasets = list_sample_datasets()
    return {
        "status": "ok",
        "miner_exe": str(exe),
        "datasets_count": len(datasets),
        "default_benchmark_available": DEFAULT_BENCHMARK_CSV.exists(),
    }


@app.get("/api/datasets", response_model=list[DatasetInfo])
def get_datasets() -> list[DatasetInfo]:
    return list_sample_datasets()


@app.post("/api/upload", response_model=DatasetInfo)
async def upload_dataset(file: UploadFile = File(...)) -> DatasetInfo:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename")
    content = await file.read()
    if len(content) > 20 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File exceeds 20 MB limit")
    try:
        return save_uploaded_dataset(file.filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/mine", response_model=MineResponse)
def mine_patterns(req: MineRequest) -> MineResponse:
    try:
        return run_mining(req)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/trace", response_model=TraceResponse)
def trace_pattern(req: TraceRequest) -> TraceResponse:
    try:
        return run_trace(req)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, RuntimeError, IndexError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/benchmark/default", response_model=BenchmarkSummaryResponse)
def get_default_benchmark() -> BenchmarkSummaryResponse:
    if not DEFAULT_BENCHMARK_CSV.exists():
        raise HTTPException(status_code=404, detail=f"Default CSV not found: {DEFAULT_BENCHMARK_CSV}")
    text = DEFAULT_BENCHMARK_CSV.read_text(encoding="utf-8-sig", errors="replace")
    return parse_benchmark_csv(text, DEFAULT_BENCHMARK_CSV.name)


@app.post("/api/benchmark/upload", response_model=BenchmarkSummaryResponse)
async def upload_benchmark_csv(file: UploadFile = File(...)) -> BenchmarkSummaryResponse:
    content = await file.read()
    text = content.decode("utf-8-sig", errors="replace")
    try:
        return parse_benchmark_csv(text, file.filename or "benchmark.csv")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/algorithms", response_model=list[AlgorithmInfo])
def get_algorithms() -> list[AlgorithmInfo]:
    return list_algorithms()


@app.post("/api/compare", response_model=CompareResponse)
def compare_algorithms(req: CompareRequest) -> CompareResponse:
    try:
        return run_algorithm_comparison(req)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
