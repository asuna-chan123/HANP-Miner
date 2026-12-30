import React, { useMemo, useRef, useState } from 'react';
import { Crosshair, Download, GitBranch, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react';
import type { NettreeEdge, NettreeNode, TraceResponse } from '../api';

interface NettreeViewProps {
  trace: TraceResponse | null;
  selectedOccIndex: number | null;
  maxNodes: number;
  onChangeMaxNodes: (n: number) => void;
  onSelectOccurrence: (occIndex: number) => void;
  onFocusOccurrenceInGraph: (occIndex: number, focusPos: number) => void;
}

export function downloadSvgElement(svgEl: SVGSVGElement | null, filenameBase: string, asPng: boolean) {
  if (!svgEl) return;
  const clone = svgEl.cloneNode(true) as SVGSVGElement;
  const vb = svgEl.viewBox.baseVal;
  const width = vb && vb.width > 0 ? vb.width : svgEl.clientWidth || 900;
  const height = vb && vb.height > 0 ? vb.height : svgEl.clientHeight || 480;
  clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
  clone.setAttribute('width', String(width));
  clone.setAttribute('height', String(height));

  // Inject solid white background for report readability
  const bg = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
  bg.setAttribute('width', '100%');
  bg.setAttribute('height', '100%');
  bg.setAttribute('fill', '#ffffff');
  clone.insertBefore(bg, clone.firstChild);

  const serializer = new XMLSerializer();
  const svgStr = serializer.serializeToString(clone);

  if (!asPng) {
    const blob = new Blob([svgStr], { type: 'image/svg+xml;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${filenameBase}.svg`;
    a.click();
    URL.revokeObjectURL(url);
    return;
  }

  const img = new Image();
  const svgBlob = new Blob([svgStr], { type: 'image/svg+xml;charset=utf-8' });
  const url = URL.createObjectURL(svgBlob);
  img.onload = () => {
    const scale = 2;
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext('2d');
    if (ctx) {
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.scale(scale, scale);
      ctx.drawImage(img, 0, 0, width, height);
      canvas.toBlob((pngBlob) => {
        if (pngBlob) {
          const pngUrl = URL.createObjectURL(pngBlob);
          const a = document.createElement('a');
          a.href = pngUrl;
          a.download = `${filenameBase}.png`;
          a.click();
          URL.revokeObjectURL(pngUrl);
        }
      }, 'image/png');
    }
    URL.revokeObjectURL(url);
  };
  img.src = url;
}

export const NettreeView: React.FC<NettreeViewProps> = ({
  trace,
  selectedOccIndex,
  maxNodes,
  onChangeMaxNodes,
  onSelectOccurrence,
  onFocusOccurrenceInGraph,
}) => {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [zoom, setZoom] = useState<number>(1);
  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [dragging, setDragging] = useState<{ x: number; y: number } | null>(null);

  const activeOcc = useMemo(() => {
    if (!trace || selectedOccIndex === null) return null;
    return trace.occurrences.find((o) => o.occ_index === selectedOccIndex) ?? null;
  }, [trace, selectedOccIndex]);

  const activeNodeSet = useMemo(() => {
    const s = new Set<string>();
    if (activeOcc) {
      for (const id of activeOcc.node_ids) s.add(id);
    }
    return s;
  }, [activeOcc]);

  // Check if active occurrence's nodes are currently present in the shown Nettree slice
  const activeOccMissingFromGraph = useMemo(() => {
    if (!trace || !activeOcc) return false;
    const shownIds = new Set(trace.nodes.map((n) => n.id));
    return activeOcc.node_ids.some((id) => !shownIds.has(id));
  }, [trace, activeOcc]);

  const layout = useMemo(() => {
    if (!trace || trace.nodes.length === 0) {
      return {
        width: 820,
        height: 300,
        coords: new Map<string, { x: number; y: number; node: NettreeNode }>(),
        levels: 0,
      };
    }

    const byLevel = new Map<number, NettreeNode[]>();
    let maxLv = 0;
    for (const nd of trace.nodes) {
      if (nd.level > maxLv) maxLv = nd.level;
      const arr = byLevel.get(nd.level) ?? [];
      arr.push(nd);
      byLevel.set(nd.level, arr);
    }

    let maxPerRow = 1;
    for (const arr of byLevel.values()) {
      arr.sort((a, b) => a.pos - b.pos);
      if (arr.length > maxPerRow) maxPerRow = arr.length;
    }

    const padX = 72;
    const padY = 48;
    const nodeGapX = 64;
    const levelGapY = 92;
    const width = Math.max(760, padX * 2 + Math.max(1, maxPerRow - 1) * nodeGapX);
    const height = Math.max(250, padY * 2 + maxLv * levelGapY + 24);

    const coords = new Map<string, { x: number; y: number; node: NettreeNode }>();
    for (let lv = 0; lv <= maxLv; lv++) {
      const arr = byLevel.get(lv) ?? [];
      const rowWidth = Math.max(0, (arr.length - 1) * nodeGapX);
      const startX = (width - rowWidth) / 2;
      const y = padY + lv * levelGapY;
      arr.forEach((node, idx) => {
        coords.set(node.id, { x: startX + idx * nodeGapX, y, node });
      });
    }

    return { width, height, coords, levels: maxLv + 1 };
  }, [trace]);

  const sortedEdges = useMemo(() => {
    if (!trace) return [] as NettreeEdge[];
    // Draw uncounted edges first, then counted, then active occurrence on top
    return [...trace.edges].sort((a, b) => {
      const score = (e: NettreeEdge) =>
        selectedOccIndex !== null && e.occ_index === selectedOccIndex ? 2 : e.is_counted ? 1 : 0;
      return score(a) - score(b);
    });
  }, [trace, selectedOccIndex]);

  return (
    <section className="card">
      <div className="card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <h2 className="card-title">
            <GitBranch size={16} color="#2563eb" />
            Đồ thị Nettree (NETGAP)
          </h2>
          {trace && (
            <>
              <span className="badge">
                Nút: {trace.shown_nodes} / {trace.total_nodes}
              </span>
              <span className="badge">
                Cạnh: {trace.shown_edges} / {trace.total_edges}
              </span>
              {trace.truncated && (
                <span className="badge badge-amber">
                  Giới hạn {trace.max_nodes} nút
                </span>
              )}
            </>
          )}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          <label style={{ fontSize: 12, color: 'var(--text-soft)', fontWeight: 600 }}>Giới hạn nút:</label>
          <select
            className="select"
            style={{ width: 'auto', padding: '4px 8px', fontSize: 12 }}
            value={maxNodes}
            onChange={(e) => onChangeMaxNodes(Number(e.target.value))}
          >
            {[20, 50, 100, 200, 300, 500, 800].map((n) => (
              <option key={n} value={n}>{n} nút</option>
            ))}
          </select>

          <button type="button" className="btn btn-sm" onClick={() => setZoom((z) => Math.min(3, +(z * 1.2).toFixed(2)))} title="Phóng to đồ thị">
            <ZoomIn size={14} />
          </button>
          <button type="button" className="btn btn-sm" onClick={() => setZoom((z) => Math.max(0.35, +(z / 1.2).toFixed(2)))} title="Thu nhỏ đồ thị">
            <ZoomOut size={14} />
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              setZoom(1);
              setPan({ x: 0, y: 0 });
            }}
            title="Đặt lại khung nhìn"
          >
            <RotateCcw size={14} />
          </button>
          <button
            type="button"
            className="btn btn-sm"
            disabled={!trace || trace.nodes.length === 0}
            onClick={() => downloadSvgElement(svgRef.current, `nettree_${trace?.motif ?? 'motif'}`, false)}
          >
            <Download size={14} /> SVG
          </button>
          <button
            type="button"
            className="btn btn-sm"
            disabled={!trace || trace.nodes.length === 0}
            onClick={() => downloadSvgElement(svgRef.current, `nettree_${trace?.motif ?? 'motif'}`, true)}
          >
            <Download size={14} /> PNG
          </button>
        </div>
      </div>

      <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {activeOcc && activeOccMissingFromGraph && (
          <div
            style={{
              background: 'var(--amber-soft)',
              border: '1px solid #fde68a',
              borderRadius: 8,
              padding: '8px 12px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 10,
              fontSize: 12,
            }}
          >
            <span>
              Lần xuất hiện <strong>#{activeOcc.occ_index + 1}</strong> nằm ngoài cửa sổ nút hiện tại (vì đồ thị đang giới hạn {maxNodes} nút).
            </span>
            <button
              type="button"
              className="btn btn-sm btn-primary"
              onClick={() => {
                const mid = Math.floor(
                  (activeOcc.positions[0] + activeOcc.positions[activeOcc.positions.length - 1]) / 2
                );
                onFocusOccurrenceInGraph(activeOcc.occ_index, mid);
              }}
            >
              <Crosshair size={14} /> Lấy cửa sổ Nettree quanh lần #{activeOcc.occ_index + 1}
            </button>
          </div>
        )}

        {/* Legend */}
        <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', fontSize: 12, color: 'var(--text-muted)' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <span style={{ width: 12, height: 12, borderRadius: '50%', background: '#f59e0b', display: 'inline-block', border: '2px solid #92400e' }} />
            Đường đi đang chọn
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <span style={{ width: 12, height: 12, borderRadius: '50%', background: '#0d9488', display: 'inline-block' }} />
            Đường đi được NETGAP đếm
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <span style={{ width: 12, height: 12, borderRadius: '50%', background: '#e2e8f0', display: 'inline-block', border: '1px solid #94a3b8' }} />
            Nhánh không được chọn / chưa dùng
          </span>
        </div>

        {!trace || trace.nodes.length === 0 ? (
          <div style={{ padding: 36, textAlign: 'center', color: 'var(--text-soft)', fontSize: 13 }}>
            {trace ? 'Không có nút Nettree nào cho motif trên chuỗi này.' : 'Chọn một motif để dựng đồ thị Nettree.'}
          </div>
        ) : (
          <div
            style={{
              border: '1px solid var(--border)',
              borderRadius: 8,
              background: '#fcfcfd',
              overflow: 'hidden',
              cursor: dragging ? 'grabbing' : 'grab',
              height: 410,
            }}
            onMouseDown={(e) => setDragging({ x: e.clientX - pan.x, y: e.clientY - pan.y })}
            onMouseMove={(e) => {
              if (dragging) setPan({ x: e.clientX - dragging.x, y: e.clientY - dragging.y });
            }}
            onMouseUp={() => setDragging(null)}
            onMouseLeave={() => setDragging(null)}
          >
            <svg
              ref={svgRef}
              viewBox={`0 0 ${layout.width} ${layout.height}`}
              style={{ width: '100%', height: '100%', display: 'block' }}
            >
              <g transform={`translate(${pan.x}, ${pan.y}) scale(${zoom})`}>
                {/* Level labels */}
                {Array.from({ length: layout.levels }).map((_, lv) => (
                  <text
                    key={`lv-${lv}`}
                    x={16}
                    y={48 + lv * 92 + 4}
                    fontSize={12}
                    fontWeight={700}
                    fill="#64748b"
                    fontFamily="monospace"
                  >
                    L{lv} ({trace.motif[lv]})
                  </text>
                ))}

                {/* Edges */}
                {sortedEdges.map((edge, idx) => {
                  const s = layout.coords.get(edge.source);
                  const t = layout.coords.get(edge.target);
                  if (!s || !t) return null;
                  const isActive = selectedOccIndex !== null && edge.occ_index === selectedOccIndex;
                  const stroke = isActive ? '#f59e0b' : edge.is_counted ? '#0d9488' : '#cbd5e1';
                  const strokeWidth = isActive ? 3.2 : edge.is_counted ? 2 : 1.1;
                  const mx = (s.x + t.x) / 2;
                  const my = (s.y + t.y) / 2;

                  return (
                    <g
                      key={`${edge.source}-${edge.target}-${idx}`}
                      style={{ cursor: edge.occ_index >= 0 ? 'pointer' : 'default' }}
                      onClick={(e) => {
                        e.stopPropagation();
                        if (edge.occ_index >= 0) onSelectOccurrence(edge.occ_index);
                      }}
                    >
                      <line
                        x1={s.x}
                        y1={s.y}
                        x2={t.x}
                        y2={t.y}
                        stroke={stroke}
                        strokeWidth={strokeWidth}
                        strokeOpacity={isActive ? 1 : edge.is_counted ? 0.85 : 0.7}
                      />
                      {isActive && (
                        <g>
                          <rect
                            x={mx - 18}
                            y={my - 10}
                            width={36}
                            height={18}
                            rx={4}
                            fill="#fffbeb"
                            stroke="#f59e0b"
                            strokeWidth={1}
                          />
                          <text
                            x={mx}
                            y={my + 3}
                            textAnchor="middle"
                            fontSize={10}
                            fontWeight={700}
                            fill="#92400e"
                            fontFamily="monospace"
                          >
                            g={edge.gap}
                          </text>
                        </g>
                      )}
                    </g>
                  );
                })}

                {/* Nodes */}
                {trace.nodes.map((nd) => {
                  const pos = layout.coords.get(nd.id);
                  if (!pos) return null;
                  const isActive = activeNodeSet.has(nd.id);
                  const fill = isActive ? '#fef3c7' : nd.is_counted ? '#ccfbf1' : '#f1f5f9';
                  const stroke = isActive ? '#d97706' : nd.is_counted ? '#0d9488' : '#94a3b8';
                  const textFill = isActive ? '#92400e' : nd.is_counted ? '#115e59' : '#475569';

                  return (
                    <g
                      key={nd.id}
                      transform={`translate(${pos.x}, ${pos.y})`}
                      style={{ cursor: nd.occ_index >= 0 ? 'pointer' : 'default' }}
                      onClick={(e) => {
                        e.stopPropagation();
                        if (nd.occ_index >= 0) onSelectOccurrence(nd.occ_index);
                      }}
                    >
                      <title>
                        {`Nút ${nd.id}: ký hiệu '${nd.char}' tại vị trí ${nd.pos}${
                          nd.occ_index >= 0 ? ` (thuộc lần xuất hiện #${nd.occ_index + 1})` : ' (không nằm trong đường đi được đếm)'
                        }`}
                      </title>
                      {isActive && (
                        <circle r={22} fill="none" stroke="#f59e0b" strokeWidth={2} strokeOpacity={0.5} />
                      )}
                      <circle r={17} fill={fill} stroke={stroke} strokeWidth={isActive ? 2.5 : 1.6} />
                      <text
                        y={-1}
                        textAnchor="middle"
                        fontSize={12}
                        fontWeight={700}
                        fill={textFill}
                        fontFamily="monospace"
                      >
                        {nd.char}
                      </text>
                      <text
                        y={11}
                        textAnchor="middle"
                        fontSize={9}
                        fill={textFill}
                        fontFamily="monospace"
                      >
                        @{nd.pos}
                      </text>
                    </g>
                  );
                })}
              </g>
            </svg>
          </div>
        )}
      </div>
    </section>
  );
};
