import { useMemo, useState } from 'react';
import type { MoneyFlowGraph as GraphData } from '../types';

type Point = { x: number; y: number };

export default function MoneyFlowGraph({ data, onAccount }: { data: GraphData; onAccount?: (id: string) => void }) {
  const [selected, setSelected] = useState('');
  const layout = useMemo(() => {
    const width = 1280;
    const centerX = width / 2;
    const core = data.nodes.filter((node) => node.hop === 0);
    const expanded = data.nodes.filter((node) => node.hop > 0);
    const sideSlots = { left: 0, right: 0 };
    const coords = new Map<string, Point>();

    expanded.forEach((node, index) => {
      const side = index % 2 === 0 ? 'left' : 'right';
      const slot = sideSlots[side]++;
      const direction = side === 'left' ? -1 : 1;
      const hopOffset = Math.max(0, Math.min(node.hop - 1, 2));
      coords.set(node.id, {
        x: centerX + direction * (190 + hopOffset * 155),
        y: 64 + slot * 76,
      });
    });

    const coreStart = Math.max(54, (Math.max(sideSlots.left, sideSlots.right) * 76 + 100 - Math.max(0, core.length - 1) * 76) / 2);
    core.forEach((node, index) => coords.set(node.id, { x: centerX, y: coreStart + index * 76 }));
    const height = Math.max(520, Math.max(sideSlots.left, sideSlots.right) * 76 + 150, core.length * 76 + 150);
    return { coords, width, height };
  }, [data]);

  if (!data.nodes.length) {
    return <div className="empty-state"><strong>No transaction network available</strong><span>This case has no matched or alert-linked transaction records yet.</span></div>;
  }

  return <div className="graph-shell">
    <div className="graph-toolbar">
      <div className="graph-legend">
        <span><i className="legend-core"/>Alert-linked account / transfer</span>
        <span><i className="legend-node"/>Connected account</span>
        <span><i className="legend-edge"/>Transfer direction</span>
      </div>
      <span>{data.nodes.length} accounts · {data.edges.length} transfers</span>
    </div>
    <div className="graph-canvas">
      <svg viewBox={`0 0 ${layout.width} ${layout.height}`} role="img" aria-label="Directed transaction network graph">
        <defs>
          <marker id="fraudshield-arrow-head" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto">
            <path d="M0,0 L0,6 L8,3 z" fill="#8198b0"/>
          </marker>
        </defs>
        {data.edges.map((edge) => {
          const source = layout.coords.get(edge.source);
          const target = layout.coords.get(edge.target);
          if (!source || !target) return null;
          const forward = target.x >= source.x;
          const x1 = source.x + (forward ? 72 : -72);
          const x2 = target.x + (forward ? -72 : 72);
          const midX = (x1 + x2) / 2;
          const midY = (source.y + target.y) / 2 - 10;
          return <g key={edge.id}>
            <title>{`Transaction ${edge.transaction_id}: Account ${data.nodes.find((n) => n.id === edge.source)?.account_id} to Account ${data.nodes.find((n) => n.id === edge.target)?.account_id}; ${edge.amount.toFixed(2)} AMLSim units; simulation step ${edge.simulation_step}.`}</title>
            <path d={`M${x1},${source.y} Q${midX},${midY} ${x2},${target.y}`} fill="none"
              stroke={edge.is_core ? '#d28b42' : '#98aabd'} strokeWidth={edge.is_core ? 2.5 : 1.35}
              opacity={edge.is_core ? 1 : .62} markerEnd="url(#fraudshield-arrow-head)"/>
            <text x={midX} y={midY - 5} className="edge-label">{edge.amount.toFixed(2)} · S{edge.simulation_step}</text>
          </g>;
        })}
        {data.nodes.map((node) => {
          const point = layout.coords.get(node.id)!;
          const active = selected === node.id;
          return <g key={node.id} className="graph-node" onClick={() => { setSelected(node.id); onAccount?.(node.account_id); }}
            onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); setSelected(node.id); onAccount?.(node.account_id); } }}
            role="button" tabIndex={0} aria-label={`Open account ${node.account_id} intelligence`}>
            <rect x={point.x - 70} y={point.y - 25} width="140" height="50" rx="10"
              fill={node.is_core ? '#fff4e8' : active ? '#e9f2fb' : '#ffffff'}
              stroke={active ? '#2f6c9c' : node.is_core ? '#d59a57' : '#b8c8d7'}
              strokeWidth={active ? 2.5 : node.is_core ? 2 : 1.3}/>
            <text x={point.x} y={point.y - 3} textAnchor="middle" className="node-title">{`Account ${node.account_id}`}</text>
            <text x={point.x} y={point.y + 13} textAnchor="middle" className="node-sub">
              {node.risk_level === 'NOT_ASSESSED' ? 'Not assessed' : `${node.risk_level} · ${node.risk_score.toFixed(0)} risk`}
            </text>
          </g>;
        })}
      </svg>
    </div>
    {selected && <div className="graph-selected">Selected account <strong>{data.nodes.find((n) => n.id === selected)?.account_id}</strong></div>}
    <div className="graph-footnote">{data.note} {data.contains_cycle ? 'A directed cycle is present in the displayed subgraph.' : ''}</div>
  </div>;
}
