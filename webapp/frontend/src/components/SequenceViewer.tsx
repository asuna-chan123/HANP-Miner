import React, { useEffect, useMemo, useState } from 'react';
import { ArrowRight, ChevronLeft, ChevronRight, Crosshair, Search, ZoomIn, ZoomOut } from 'lucide-react';
import type { MotifOccurrence, TraceResponse } from '../api';

interface SequenceViewerProps {
  trace: TraceResponse | null;
  isLoading: boolean;
  selectedOccIndex: number | null;
  onSelectOccurrence: (occIndex: number) => void;
  onSelectSeqIndex: (seqIndex: number) => void;
}

const WINDOW_OPTIONS = [60, 120, 240, 480];

export const SequenceViewer: React.FC<SequenceViewerProps> = ({
  trace,
  isLoading,
  selectedOccIndex,
  onSelectOccurrence,
  onSelectSeqIndex,
}) => {
  const [windowSize, setWindowSize] = useState<number>(120);
  const [windowStart, setWindowStart] = useState<number>(0);

  const activeOcc: MotifOccurrence | null = useMemo(() => {
    if (!trace || selectedOccIndex === null) return null;
    return trace.occurrences.find((o) => o.occ_index === selectedOccIndex) ?? null;
  }, [trace, selectedOccIndex]);

  // Reset window start when sequence or trace changes
  useEffect(() => {
    if (!trace) return;
    if (activeOcc && activeOcc.positions.length > 0) {
      const firstPos = activeOcc.positions[0];
      const lastPos = activeOcc.positions[activeOcc.positions.length - 1];
      if (firstPos < windowStart || lastPos >= windowStart + windowSize) {
        const centered = Math.max(0, Math.floor((firstPos + lastPos) / 2 - windowSize / 2));
        const clamped = Math.min(centered, Math.max(0, trace.sequence_length - windowSize));
        setWindowStart(clamped);
      }
    } else if (windowStart >= trace.sequence_length) {
      setWindowStart(0);
    }
  }, [trace, activeOcc, windowSize]);

  const jumpToOccurrence = (occ: MotifOccurrence) => {
    if (!trace || occ.positions.length === 0) return;
    const mid = Math.floor((occ.positions[0] + occ.positions[occ.positions.length - 1]) / 2);
    const nextStart = Math.max(0, Math.min(mid - Math.floor(windowSize / 2), Math.max(0, trace.sequence_length - windowSize)));
    setWindowStart(nextStart);
  };

  // Map positions in current window to any occurrence and active occurrence
  const { posToOcc, activePosSet, activeGapSet } = useMemo(() => {
    const map = new Map<number, number>();
    const activeSet = new Set<number>();
    const gapSet = new Set<number>();
    if (!trace) return { posToOcc: map, activePosSet: activeSet, activeGapSet: gapSet };

    for (const occ of trace.occurrences) {
      for (const p of occ.positions) {
        if (!map.has(p)) map.set(p, occ.occ_index);
      }
    }
    if (activeOcc) {
      for (const p of activeOcc.positions) {
        activeSet.add(p);
      }
      for (let i = 0; i + 1 < activeOcc.positions.length; i++) {
        for (let g = activeOcc.positions[i] + 1; g < activeOcc.positions[i + 1]; g++) {
          gapSet.add(g);
        }
      }
    }
    return { posToOcc: map, activePosSet: activeSet, activeGapSet: gapSet };
  }, [trace, activeOcc]);

  if (isLoading && !trace) {
    return (
      <section className="card">
        <div className="card-header">
          <h2 className="card-title"><Search size={16} color="#0d9488" /> Vùng xem chuỗi & các lần xuất hiện NETGAP</h2>
        </div>
        <div className="card-body" style={{ color: 'var(--text-soft)', fontSize: 13 }}>
          Đang truy xuất vết NETGAP từ C++...
        </div>
      </section>
    );
  }

  if (!trace) {
    return (
      <section className="card">
        <div className="card-header">
          <h2 className="card-title"><Search size={16} color="#0d9488" /> Vùng xem chuỗi & các lần xuất hiện NETGAP</h2>
        </div>
        <div className="card-body" style={{ color: 'var(--text-soft)', fontSize: 13 }}>
          Nhấp vào một motif trong bảng Top-K bên trái để xem chuỗi, gap và đồ thị Nettree.
        </div>
      </section>
    );
  }

  const endPos = Math.min(trace.sequence_length, windowStart + windowSize);
  const sliceChars = trace.sequence.slice(windowStart, endPos).split('');
  const maxStart = Math.max(0, trace.sequence_length - windowSize);

  const zoomIn = () => {
    const idx = WINDOW_OPTIONS.indexOf(windowSize);
    if (idx > 0) setWindowSize(WINDOW_OPTIONS[idx - 1]);
  };
  const zoomOut = () => {
    const idx = WINDOW_OPTIONS.indexOf(windowSize);
    if (idx >= 0 && idx < WINDOW_OPTIONS.length - 1) setWindowSize(WINDOW_OPTIONS[idx + 1]);
  };

  return (
    <section className="card">
      <div className="card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <h2 className="card-title">
            <Search size={16} color="#0d9488" />
            Vùng xem chuỗi
          </h2>
          <span className="badge badge-primary mono">Motif: {trace.motif}</span>
          <span className="badge badge-teal">
            Support chuỗi #{trace.seq_index + 1}: {trace.support} (Tổng toàn bộ: {trace.total_support})
          </span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <label style={{ fontSize: 12, color: 'var(--text-soft)', fontWeight: 600 }}>Chuỗi:</label>
          <select
            className="select"
            style={{ width: 'auto', minWidth: 210, padding: '5px 8px', fontSize: 12 }}
            value={trace.seq_index}
            onChange={(e) => onSelectSeqIndex(Number(e.target.value))}
          >
            {trace.sequence_supports.length > 0 ? (
              trace.sequence_supports.map((s) => (
                <option key={s.seq_index} value={s.seq_index}>
                  Chuỗi #{s.seq_index + 1} (dài {s.length}, supp={s.support})
                </option>
              ))
            ) : (
              <option value={trace.seq_index}>
                Chuỗi #{trace.seq_index + 1} (dài {trace.sequence_length}, supp={trace.support})
              </option>
            )}
          </select>
        </div>
      </div>

      <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        {/* Zoom & pan toolbar */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <button type="button" className="btn btn-sm" onClick={zoomIn} disabled={windowSize === WINDOW_OPTIONS[0]} title="Phóng to (giảm số ký tự hiển thị)">
              <ZoomIn size={14} /> Phóng to
            </button>
            <button type="button" className="btn btn-sm" onClick={zoomOut} disabled={windowSize === WINDOW_OPTIONS[WINDOW_OPTIONS.length - 1]} title="Thu nhỏ">
              <ZoomOut size={14} /> Thu nhỏ
            </button>
            <select
              className="select"
              style={{ width: 'auto', padding: '4px 8px', fontSize: 12 }}
              value={windowSize}
              onChange={(e) => setWindowSize(Number(e.target.value))}
            >
              {WINDOW_OPTIONS.map((w) => (
                <option key={w} value={w}>{w} ký tự/khung</option>
              ))}
            </select>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <button
              type="button"
              className="btn btn-sm"
              disabled={windowStart === 0}
              onClick={() => setWindowStart((s) => Math.max(0, s - Math.floor(windowSize / 2)))}
            >
              <ChevronLeft size={14} /> Trước
            </button>
            <span className="mono" style={{ fontSize: 12, color: 'var(--text-muted)' }}>
              [{windowStart} .. {Math.max(0, endPos - 1)}] / {trace.sequence_length}
            </span>
            <button
              type="button"
              className="btn btn-sm"
              disabled={windowStart >= maxStart}
              onClick={() => setWindowStart((s) => Math.min(maxStart, s + Math.floor(windowSize / 2)))}
            >
              Sau <ChevronRight size={14} />
            </button>
            {activeOcc && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => jumpToOccurrence(activeOcc)}
                title="Cuộn vùng xem tới lần xuất hiện đang chọn"
              >
                <Crosshair size={14} /> Tới lần #{activeOcc.occ_index + 1}
              </button>
            )}
          </div>
        </div>

        {/* Mini-map scrubber across full sequence */}
        {trace.sequence_length > windowSize && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span style={{ fontSize: 11, color: 'var(--text-soft)', whiteSpace: 'nowrap' }}>Vị trí chuỗi:</span>
            <input
              type="range"
              min={0}
              max={maxStart}
              value={windowStart}
              onChange={(e) => setWindowStart(Number(e.target.value))}
              style={{ width: '100%' }}
            />
          </div>
        )}

        {/* Active occurrence matched symbols & gaps */}
        {activeOcc && (
          <div
            style={{
              background: 'var(--amber-soft)',
              border: '1px solid #fde68a',
              borderRadius: 8,
              padding: '8px 12px',
              display: 'flex',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: 6,
              fontSize: 12,
            }}
          >
            <strong style={{ color: '#92400e' }}>Lần xuất hiện #{activeOcc.occ_index + 1}:</strong>
            {activeOcc.symbols.map((sym, idx) => (
              <React.Fragment key={idx}>
                <span className="badge badge-amber mono">
                  {sym} @{activeOcc.positions[idx]}
                </span>
                {idx < activeOcc.gaps.length && (
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 3, color: '#b45309', fontWeight: 600 }}>
                    <ArrowRight size={12} />
                    gap={activeOcc.gaps[idx]}
                  </span>
                )}
              </React.Fragment>
            ))}
          </div>
        )}

        {/* Sequence character strip */}
        <div className="seq-strip">
          {sliceChars.map((ch, i) => {
            const pos = windowStart + i;
            const occId = posToOcc.get(pos);
            const isActive = activePosSet.has(pos);
            const isGap = !isActive && activeGapSet.has(pos);
            const cls = [
              'seq-cell',
              isActive ? 'in-active-occ' : occId !== undefined ? 'in-any-occ' : '',
              isGap ? 'in-active-gap' : '',
            ]
              .filter(Boolean)
              .join(' ');
            const lc = ch.toLowerCase();
            const symCls =
              lc === 'a' ? 'sym-a' : lc === 'c' ? 'sym-c' : lc === 'g' ? 'sym-g' : lc === 't' ? 'sym-t' : '';
            return (
              <div
                key={pos}
                className={cls}
                onClick={() => {
                  if (occId !== undefined) onSelectOccurrence(occId);
                }}
                title={
                  occId !== undefined
                    ? `Vị trí ${pos} ('${ch}') — thuộc lần xuất hiện #${occId + 1}`
                    : `Vị trí ${pos} ('${ch}')`
                }
              >
                <span className="seq-pos">{pos}</span>
                <span className={`seq-char ${symCls}`}>{ch}</span>
              </div>
            );
          })}
        </div>

        {/* Occurrences list */}
        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
            <span className="field-label" style={{ margin: 0 }}>
              Các lần xuất hiện không chồng lấn được NETGAP đếm ({trace.total_occurrences}
              {trace.total_occurrences > trace.occurrences.length ? `, hiển thị ${trace.occurrences.length} đầu` : ''})
            </span>
            <span style={{ fontSize: 11, color: 'var(--text-soft)' }}>
              Nhấp một lần xuất hiện để tô sáng đồng thời trên chuỗi và Nettree
            </span>
          </div>
          {trace.occurrences.length === 0 ? (
            <div style={{ fontSize: 12, color: 'var(--text-soft)' }}>
              Motif không xuất hiện trong chuỗi này với ràng buộc gap [{trace.mingap}, {trace.maxgap}].
            </div>
          ) : (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, maxHeight: 135, overflowY: 'auto', padding: 2 }}>
              {trace.occurrences.map((occ) => {
                const isAct = occ.occ_index === selectedOccIndex;
                return (
                  <button
                    key={occ.occ_index}
                    type="button"
                    className={`occ-chip ${isAct ? 'active' : ''}`}
                    onClick={() => {
                      onSelectOccurrence(occ.occ_index);
                      jumpToOccurrence(occ);
                    }}
                  >
                    <span style={{ fontWeight: 700, color: isAct ? '#92400e' : 'var(--text)' }}>
                      #{occ.occ_index + 1} · [{occ.positions.join(', ')}]
                    </span>
                    <span className="mono" style={{ fontSize: 11, color: 'var(--text-soft)' }}>
                      {occ.gaps.length > 0 ? `gap=[${occ.gaps.join(', ')}]` : 'độ dài 1'}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </section>
  );
};
