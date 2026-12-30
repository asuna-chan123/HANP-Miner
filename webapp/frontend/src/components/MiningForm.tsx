import React, { useMemo, useRef, useState } from 'react';
import { Play, Upload, Database, Scale } from 'lucide-react';
import type { DatasetInfo, MineRequest, MiningConfig, MiningSummary, RunMode } from '../api';

interface MiningFormProps {
  datasets: DatasetInfo[];
  selectedDatasetId: string;
  onSelectDataset: (id: string) => void;
  onUploadFile: (file: File) => Promise<void>;
  onRunMine: (req: MineRequest) => Promise<void>;
  isMining: boolean;
  isUploading: boolean;
  lastSummary: MiningSummary | null;
  lastConfig: MiningConfig | null;
}

const PRESET_WEIGHTS: Record<string, Record<string, number>> = {
  dna: { a: 3, c: 6, g: 6, t: 4 },
  sales: { a: 1, b: 2, c: 0.3, d: 1, e: 5, f: 2 },
  protein: {
    a: 0.5, c: 0.9, d: 0.7, e: 0.5, f: 0.5, g: 0.7, h: 0.8, i: 0.5, k: 0.5, l: 0.5,
    m: 0.8, n: 0.6, p: 0.6, q: 0.7, r: 0.6, s: 0.5, t: 0.5, v: 0.8, w: 0.8, y: 0.6,
  },
};

export const MiningForm: React.FC<MiningFormProps> = ({
  datasets,
  selectedDatasetId,
  onSelectDataset,
  onUploadFile,
  onRunMine,
  isMining,
  isUploading,
  lastSummary,
  lastConfig,
}) => {
  const [thresholdMode, setThresholdMode] = useState<'minau' | 'topk'>('minau');
  const [minau, setMinau] = useState<number>(2500);
  const [k, setK] = useState<number>(20);
  const [mingap, setMingap] = useState<number>(0);
  const [maxgap, setMaxgap] = useState<number>(3);
  const [engineChoice, setEngineChoice] = useState<'hanp_orig' | RunMode>('dfom_full');
  const [utilPreset, setUtilPreset] = useState<'dna' | 'sales' | 'protein' | 'custom'>('dna');
  const [customUtil, setCustomUtil] = useState<string>('a=3,c=6,g=6,t=4');
  const [showWeights, setShowWeights] = useState<boolean>(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const activeDataset = useMemo(
    () => datasets.find((d) => d.id === selectedDatasetId) ?? null,
    [datasets, selectedDatasetId]
  );

  const handleDatasetChange = (newId: string) => {
    onSelectDataset(newId);
    const ds = datasets.find((d) => d.id === newId);
    if (ds) {
      if (ds.suggested_util === 'dna' || ds.suggested_util === 'sales' || ds.suggested_util === 'protein') {
        setUtilPreset(ds.suggested_util);
      } else {
        setUtilPreset('custom');
        setCustomUtil(ds.suggested_util);
      }
    }
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    await onUploadFile(file);
    e.target.value = '';
  };

  const effectiveUtil = utilPreset === 'custom' ? customUtil.trim() : utilPreset;

  const activeWeightMap = useMemo(() => {
    if (utilPreset !== 'custom') return PRESET_WEIGHTS[utilPreset];
    const map: Record<string, number> = {};
    for (const part of customUtil.split(/[,;\n]+/)) {
      const m = part.trim().match(/^(\S)\s*[=:]\s*([0-9.]+)$/);
      if (m) map[m[1]] = Number(m[2]);
    }
    return map;
  }, [utilPreset, customUtil]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedDatasetId) return;
    const isOrig = engineChoice === 'hanp_orig';
    onRunMine({
      dataset_id: selectedDatasetId,
      threshold_mode: thresholdMode,
      minau: thresholdMode === 'minau' ? Math.max(0.001, Number(minau) || 1) : null,
      k: thresholdMode === 'topk' ? Math.max(1, Number(k) || 1) : null,
      mingap: Math.max(0, Number(mingap) || 0),
      maxgap: Math.max(Number(mingap) || 0, Number(maxgap) || 0),
      mode: isOrig ? 'netgap' : engineChoice,
      engine: isOrig ? 'hanp_orig' : 'topk_au',
      util: effectiveUtil || 'dna',
    });
  };

  return (
    <section className="card">
      <div className="card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <h2 className="card-title">
            <Database size={16} color="#2563eb" />
            Cấu hình khai phá HANP-Miner
          </h2>
          <div className="nav-tabs" style={{ padding: 2 }}>
            <button
              type="button"
              className={`nav-tab ${thresholdMode === 'minau' ? 'active' : ''}`}
              style={{ padding: '4px 10px', fontSize: 12 }}
              onClick={() => setThresholdMode('minau')}
            >
              Theo ngưỡng MinAU (Gốc)
            </button>
            <button
              type="button"
              className={`nav-tab ${thresholdMode === 'topk' ? 'active' : ''}`}
              style={{ padding: '4px 10px', fontSize: 12 }}
              onClick={() => setThresholdMode('topk')}
            >
              Theo Top-K (k)
            </button>
          </div>
        </div>

        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          {activeDataset && (
            <span className="badge badge-primary">
              {activeDataset.num_sequences} chuỗi · {activeDataset.total_symbols.toLocaleString()} ký tự · |Σ|={activeDataset.alphabet.length}
            </span>
          )}
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setShowWeights((v) => !v)}
          >
            <Scale size={14} />
            {showWeights ? 'Ẩn bảng trọng số' : 'Xem/sửa trọng số'}
          </button>
          <input
            ref={fileInputRef}
            type="file"
            accept=".txt,.seq,.dat"
            style={{ display: 'none' }}
            onChange={handleFileChange}
          />
          <button
            type="button"
            className="btn btn-sm"
            disabled={isUploading}
            onClick={() => fileInputRef.current?.click()}
          >
            <Upload size={14} />
            {isUploading ? 'Đang tải...' : 'Tải tệp chuỗi (.txt)'}
          </button>
        </div>
      </div>

      <form className="card-body" onSubmit={handleSubmit}>
        <div className="mining-grid">
          <div>
            <label className="field-label" htmlFor="dataset-select">Dữ liệu chuỗi</label>
            <select
              id="dataset-select"
              className="select"
              value={selectedDatasetId}
              onChange={(e) => handleDatasetChange(e.target.value)}
            >
              {datasets.map((ds) => (
                <option key={ds.id} value={ds.id}>
                  [{ds.source === 'upload' ? 'Tải lên' : ds.source === 'scale' ? 'Scale' : 'Mẫu'}] {ds.name} ({ds.num_sequences} seq, {ds.total_symbols.toLocaleString()} sym)
                </option>
              ))}
            </select>
          </div>

          {thresholdMode === 'minau' ? (
            <div>
              <label className="field-label" htmlFor="minau-input">Ngưỡng MinAU</label>
              <input
                id="minau-input"
                type="number"
                step="any"
                className="input"
                min={0.001}
                value={minau}
                onChange={(e) => setMinau(Number(e.target.value))}
              />
            </div>
          ) : (
            <div>
              <label className="field-label" htmlFor="k-input">Top-K (k)</label>
              <input
                id="k-input"
                type="number"
                className="input"
                min={1}
                max={5000}
                value={k}
                onChange={(e) => setK(Number(e.target.value))}
              />
            </div>
          )}

          <div>
            <label className="field-label" htmlFor="mingap-input">MinGap</label>
            <input
              id="mingap-input"
              type="number"
              className="input"
              min={0}
              max={1000}
              value={mingap}
              onChange={(e) => setMingap(Number(e.target.value))}
            />
          </div>

          <div>
            <label className="field-label" htmlFor="maxgap-input">MaxGap</label>
            <input
              id="maxgap-input"
              type="number"
              className="input"
              min={mingap}
              max={1000}
              value={maxgap}
              onChange={(e) => setMaxgap(Number(e.target.value))}
            />
          </div>

          <div>
            <label className="field-label" htmlFor="mode-select">Thuật toán / Chế độ</label>
            <select
              id="mode-select"
              className="select"
              value={engineChoice}
              onChange={(e) => setEngineChoice(e.target.value as 'hanp_orig' | RunMode)}
            >
              <option value="hanp_orig">HANP-Miner.exe (Gốc)</option>
              <option value="dfom_full">dfom_full (Nhanh nhất)</option>
              <option value="dfom_bound">dfom_bound</option>
              <option value="dfom_idx">dfom_idx</option>
              <option value="dfom_seq">dfom_seq</option>
              <option value="netgap">netgap (Nettree)</option>
            </select>
          </div>

          <div>
            <label className="field-label" htmlFor="util-select">Bảng trọng số (--util)</label>
            <select
              id="util-select"
              className="select"
              value={utilPreset}
              onChange={(e) => setUtilPreset(e.target.value as typeof utilPreset)}
            >
              <option value="dna">DNA (a=3, c=6, g=6, t=4)</option>
              <option value="sales">Sales / Baby (a=1..e=5, f=2)</option>
              <option value="protein">Protein (20 amino acids)</option>
              <option value="custom">Tùy chỉnh (key=value)</option>
            </select>
          </div>

          <div>
            <button
              type="submit"
              className="btn btn-primary"
              disabled={isMining || !selectedDatasetId}
              style={{ width: '100%', height: 35 }}
            >
              <Play size={15} />
              {isMining ? 'Đang chạy C++...' : 'Chạy HANP-Miner'}
            </button>
          </div>
        </div>

        {(utilPreset === 'custom' || showWeights) && (
          <div
            style={{
              marginTop: 12,
              padding: '10px 12px',
              background: '#f8fafc',
              border: '1px solid #e2e8f0',
              borderRadius: 8,
              display: 'flex',
              flexDirection: 'column',
              gap: 8,
            }}
          >
            {utilPreset === 'custom' && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <span className="field-label" style={{ margin: 0, minWidth: 130 }}>
                  Chuỗi trọng số:
                </span>
                <input
                  type="text"
                  className="input mono"
                  value={customUtil}
                  onChange={(e) => setCustomUtil(e.target.value)}
                  placeholder="Ví dụ: a=3,c=6,g=6,t=4"
                />
              </div>
            )}
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
              <span style={{ fontSize: 12, fontWeight: 600, color: '#475569' }}>
                Trọng số đang dùng:
              </span>
              {Object.entries(activeWeightMap).map(([sym, w]) => (
                <span key={sym} className="badge mono">
                  {sym}: {w}
                </span>
              ))}
            </div>
          </div>
        )}
      </form>

      {lastSummary && lastConfig && (
        <div className="metrics-strip">
          <div className="metric-chip">
            <span>Chế độ</span>
            <strong>{lastSummary.mode}</strong>
          </div>
          <div className="metric-chip">
            <span>{lastConfig.threshold_mode === 'minau' ? 'MinAU' : 'Top-K'}</span>
            <strong>
              {lastConfig.threshold_mode === 'minau'
                ? (lastConfig.minau ?? lastSummary.tau).toLocaleString()
                : `k=${lastConfig.k}`}
            </strong>
          </div>
          <div className="metric-chip">
            <span>Gap</span>
            <strong>[{lastConfig.mingap}, {lastConfig.maxgap}]</strong>
          </div>
          <div className="metric-chip">
            <span>Ngưỡng τ</span>
            <strong>{lastSummary.tau.toFixed(3)}</strong>
          </div>
          <div className="metric-chip">
            <span>Số mẫu</span>
            <strong>{lastSummary.returned}</strong>
          </div>
          <div className="metric-chip">
            <span>Wall-clock (tiến trình)</span>
            <strong>{lastSummary.wall_ms.toFixed(3)} ms</strong>
          </div>
          <div className="metric-chip">
            <span>Internal C++ (CLI)</span>
            <strong>{lastSummary.internal_ms.toFixed(3)} ms</strong>
          </div>
          <div className="metric-chip">
            <span>Peak WS RAM</span>
            <strong>{lastSummary.peak_ws_mb.toFixed(3)} MB</strong>
          </div>
          {lastSummary.cli_ram_mb !== null && lastSummary.cli_ram_mb !== undefined && (
            <div className="metric-chip">
              <span>CLI Peak RAM</span>
              <strong>{lastSummary.cli_ram_mb.toFixed(3)} MB</strong>
            </div>
          )}
          <div className="metric-chip">
            <span>Peak Commit RAM</span>
            <strong>{lastSummary.peak_commit_mb.toFixed(3)} MB</strong>
          </div>
          <div className="metric-chip">
            <span>Ứng viên</span>
            <strong>{lastSummary.cands.toLocaleString()}</strong>
          </div>
          {lastSummary.cli_command && (
            <div style={{ width: '100%', fontSize: 11, color: 'var(--text-soft)', paddingTop: 2 }} className="mono">
              CLI: {lastSummary.cli_command}
            </div>
          )}
        </div>
      )}
    </section>
  );
};
