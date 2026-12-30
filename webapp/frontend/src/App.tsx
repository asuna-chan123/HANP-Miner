import React, { useEffect, useState } from 'react';
import { Activity, BarChart3, Cpu, Gauge, ShieldCheck } from 'lucide-react';
import {
  getDatasets,
  getHealth,
  runMining,
  runTrace,
  uploadDataset,
  type DatasetInfo,
  type MineRequest,
  type MineResponse,
  type PatternResult,
  type TraceResponse,
} from './api';
import { BenchmarkPanel } from './components/BenchmarkPanel';
import { ComparePanel } from './components/ComparePanel';
import { MiningForm } from './components/MiningForm';
import { NettreeView } from './components/NettreeView';
import { PatternTable } from './components/PatternTable';
import { SequenceViewer } from './components/SequenceViewer';
import { StabilityPanel } from './components/StabilityPanel';
import { VerifyPanel } from './components/VerifyPanel';

export const App: React.FC = () => {
  const [activeTab, setActiveTab] = useState<'mining' | 'verify' | 'compare' | 'stability' | 'benchmark'>('mining');
  const [backendOk, setBackendOk] = useState<boolean | null>(null);
  const [datasets, setDatasets] = useState<DatasetInfo[]>([]);
  const [selectedDatasetId, setSelectedDatasetId] = useState<string>('');
  const [isUploading, setIsUploading] = useState(false);
  const [isMining, setIsMining] = useState(false);
  const [isTracing, setIsTracing] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [mineResult, setMineResult] = useState<MineResponse | null>(null);
  const [lastMineReq, setLastMineReq] = useState<MineRequest | null>(null);
  const [selectedMotif, setSelectedMotif] = useState<string | null>(null);

  const [traceResult, setTraceResult] = useState<TraceResponse | null>(null);
  const [selectedOccIndex, setSelectedOccIndex] = useState<number | null>(null);
  const [maxNodes, setMaxNodes] = useState<number>(250);

  const loadInitialData = async () => {
    try {
      await getHealth();
      setBackendOk(true);
      const ds = await getDatasets();
      setDatasets(ds);
      if (ds.length > 0) {
        setSelectedDatasetId((prev) => {
          if (prev && ds.some((d) => d.id === prev)) return prev;
          const dna1 = ds.find((d) => d.name === 'DNA1.txt') ?? ds[0];
          return dna1.id;
        });
      }
      setErrorMsg(null);
    } catch {
      setBackendOk(false);
    }
  };

  useEffect(() => {
    loadInitialData();
  }, []);

  const handleUploadFile = async (file: File) => {
    setIsUploading(true);
    setErrorMsg(null);
    try {
      const info = await uploadDataset(file);
      setDatasets((prev) => [info, ...prev.filter((x) => x.id !== info.id)]);
      setSelectedDatasetId(info.id);
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : 'Upload thất bại');
    } finally {
      setIsUploading(false);
    }
  };

  const fetchTrace = async (
    motif: string,
    reqContext: MineRequest,
    seqIndex: number,
    nodeLimit: number,
    focusPos: number,
    focusOcc: number
  ) => {
    setIsTracing(true);
    setErrorMsg(null);
    try {
      const tr = await runTrace({
        dataset_id: reqContext.dataset_id,
        motif,
        mingap: reqContext.mingap,
        maxgap: reqContext.maxgap,
        util: reqContext.util,
        seq_index: seqIndex,
        max_nodes: nodeLimit,
        focus_pos: focusPos,
        focus_occ: focusOcc,
      });
      setTraceResult(tr);
      if (focusOcc >= 0) {
        setSelectedOccIndex(focusOcc);
      } else if (focusPos < 0) {
        setSelectedOccIndex(tr.occurrences.length > 0 ? tr.occurrences[0].occ_index : null);
      }
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : 'Lỗi truy xuất vết NETGAP');
    } finally {
      setIsTracing(false);
    }
  };

  const handleRunMine = async (req: MineRequest) => {
    setIsMining(true);
    setErrorMsg(null);
    try {
      const res = await runMining(req);
      setMineResult(res);
      setLastMineReq(req);
      if (res.patterns.length > 0) {
        // Prefer first pattern of length >= 2 if available so Nettree edges are immediately visible
        const preferred = res.patterns.find((p) => p.length >= 2) ?? res.patterns[0];
        setSelectedMotif(preferred.motif);
        await fetchTrace(preferred.motif, req, -1, maxNodes, -1, -1);
      } else {
        setSelectedMotif(null);
        setTraceResult(null);
        setSelectedOccIndex(null);
      }
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : 'Chạy HANP-Miner thất bại');
    } finally {
      setIsMining(false);
    }
  };

  const handleSelectMotif = async (pattern: PatternResult) => {
    setSelectedMotif(pattern.motif);
    if (!lastMineReq) return;
    await fetchTrace(pattern.motif, lastMineReq, -1, maxNodes, -1, -1);
  };

  const handleSelectSeqIndex = async (seqIndex: number) => {
    if (!selectedMotif || !lastMineReq) return;
    await fetchTrace(selectedMotif, lastMineReq, seqIndex, maxNodes, -1, -1);
  };

  const handleChangeMaxNodes = async (newMax: number) => {
    setMaxNodes(newMax);
    if (!selectedMotif || !lastMineReq || !traceResult) return;
    await fetchTrace(
      selectedMotif,
      lastMineReq,
      traceResult.seq_index,
      newMax,
      traceResult.focus_pos,
      traceResult.focus_occ
    );
  };

  const handleFocusOccurrenceInGraph = async (occIndex: number, focusPos: number) => {
    if (!selectedMotif || !lastMineReq || !traceResult) return;
    await fetchTrace(selectedMotif, lastMineReq, traceResult.seq_index, maxNodes, focusPos, occIndex);
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-badge">HM</div>
          <div>
            <h1>HANP-Miner Studio</h1>
            <p>Top-K High Average-Utility Nonoverlapping Sequential Pattern Mining & Nettree Trace</p>
          </div>
        </div>

        <nav className="nav-tabs" style={{ flexWrap: 'wrap' }}>
          <button
            type="button"
            className={`nav-tab ${activeTab === 'mining' ? 'active' : ''}`}
            onClick={() => setActiveTab('mining')}
          >
            <Cpu size={15} />
            Khai phá & Nettree
          </button>
          <button
            type="button"
            className={`nav-tab ${activeTab === 'verify' ? 'active' : ''}`}
            onClick={() => setActiveTab('verify')}
          >
            <ShieldCheck size={15} />
            Kiểm chứng gốc
          </button>
          <button
            type="button"
            className={`nav-tab ${activeTab === 'compare' ? 'active' : ''}`}
            onClick={() => setActiveTab('compare')}
          >
            <Gauge size={15} />
            So sánh thuật toán
          </button>
          <button
            type="button"
            className={`nav-tab ${activeTab === 'stability' ? 'active' : ''}`}
            onClick={() => setActiveTab('stability')}
          >
            <Activity size={15} />
            Độ ổn định & Excel
          </button>
          <button
            type="button"
            className={`nav-tab ${activeTab === 'benchmark' ? 'active' : ''}`}
            onClick={() => setActiveTab('benchmark')}
          >
            <BarChart3 size={15} />
            Benchmark CSV
          </button>
        </nav>

        <div className="status-pill">
          <span className={`status-dot ${backendOk === false ? 'err' : ''}`} />
          {backendOk === null
            ? 'Đang kiểm tra FastAPI...'
            : backendOk
              ? `FastAPI & C++ sẵn sàng (${datasets.length} datasets)`
              : (
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                  <span>Chưa chạy FastAPI (port 8000)</span>
                  <button type="button" className="btn btn-sm" onClick={loadInitialData} style={{ padding: '2px 8px' }}>
                    Kết nối lại
                  </button>
                </span>
              )}
        </div>
      </header>

      <main className="main-content">
        {errorMsg && <div className="error-banner">{errorMsg}</div>}

        {activeTab === 'mining' ? (
          <>
            <MiningForm
              datasets={datasets}
              selectedDatasetId={selectedDatasetId}
              onSelectDataset={setSelectedDatasetId}
              onUploadFile={handleUploadFile}
              onRunMine={handleRunMine}
              isMining={isMining}
              isUploading={isUploading}
              lastSummary={mineResult?.summary ?? null}
              lastConfig={mineResult?.config ?? null}
            />

            <div className="workspace-split">
              <PatternTable
                patterns={mineResult?.patterns ?? []}
                config={mineResult?.config ?? null}
                selectedMotif={selectedMotif}
                onSelectMotif={handleSelectMotif}
              />

              <div className="right-stack">
                <SequenceViewer
                  trace={traceResult}
                  isLoading={isTracing}
                  selectedOccIndex={selectedOccIndex}
                  onSelectOccurrence={setSelectedOccIndex}
                  onSelectSeqIndex={handleSelectSeqIndex}
                />

                <NettreeView
                  trace={traceResult}
                  selectedOccIndex={selectedOccIndex}
                  maxNodes={maxNodes}
                  onChangeMaxNodes={handleChangeMaxNodes}
                  onSelectOccurrence={setSelectedOccIndex}
                  onFocusOccurrenceInGraph={handleFocusOccurrenceInGraph}
                />
              </div>
            </div>
          </>
        ) : activeTab === 'verify' ? (
          <VerifyPanel
            datasets={datasets}
            selectedDatasetId={selectedDatasetId}
            onSelectDataset={setSelectedDatasetId}
          />
        ) : activeTab === 'compare' ? (
          <ComparePanel
            datasets={datasets}
            selectedDatasetId={selectedDatasetId}
            onSelectDataset={setSelectedDatasetId}
          />
        ) : activeTab === 'stability' ? (
          <StabilityPanel
            datasets={datasets}
            selectedDatasetId={selectedDatasetId}
            onSelectDataset={setSelectedDatasetId}
          />
        ) : (
          <BenchmarkPanel />
        )}
      </main>
    </div>
  );
};

export default App;
