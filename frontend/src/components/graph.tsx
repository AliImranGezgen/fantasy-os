"use client";
import { hierarchy, tree } from "d3-hierarchy";
import Link from "next/link";
import { useRef, useState, useEffect } from "react";
import { api } from "@/lib/api";
import {
  message,
  statusLabel,
  type Entity,
  type Page,
  type Relation,
} from "@/lib/world";

type Node = {
  id: string | null;
  name: string;
  label: string;
  children?: Node[];
};
export default function SearchGraph({ entities }: { entities: Entity[] }) {
  const [selected, setSelected] = useState("");
  const center = entities.find((e) => e.id === selected) ?? entities[0];
  if (!center) return null;
  return (
    <>
      <label>
        Merkez kayıt
        <select value={center.id} onChange={(e) => setSelected(e.target.value)}>
          {entities.map((e) => (
            <option value={e.id} key={e.id}>
              {e.name}
            </option>
          ))}
        </select>
      </label>
      <Network key={center.id} center={center} />
    </>
  );
}
function Network({ center }: { center: Entity }) {
  const [page, setPage] = useState<Page<Relation>>(),
    [error, setError] = useState(""),
    [offset, setOffset] = useState(0);
  const [zoom, scale] = useState(1),
    [pos, move] = useState({ x: 0, y: 0 });
  const drag = useRef<{ x: number; y: number } | null>(null);
  const [active, select] = useState<Node>({
    id: center.id,
    name: center.name,
    label: "",
  });
  useEffect(() => {
    let live = true;
    api<Page<Relation>>(
      `/v1/entities/${center.id}/relations?status=${center.status}&limit=12&offset=${offset}`,
    )
      .then((data) => {
        if (live) setPage(data);
      })
      .catch((e) => {
        if (live) setError(message(e));
      });
    return () => {
      live = false;
    };
  }, [center, offset]);
  const root: Node = {
    id: center.id,
    name: center.name,
    label: "",
    children: page?.items.map((r) => ({
      name: r.target,
      id: r.target_id,
      label: r.type === "wikilink" ? "Bağlantı" : r.type,
    })),
  };
  const nodes = tree<Node>()
    .size([2 * Math.PI, 190])(hierarchy(root))
    .descendants();
  function turn(n: number) {
    setPage(undefined);
    setError("");
    setOffset(n);
    select(root);
  }
  return (
    <section className="network" data-status={center.status}>
      <div className="capture-actions">
        <button onClick={() => scale(Math.min(3, zoom + 0.25))}>
          Yakınlaştır
        </button>
        <button onClick={() => scale(Math.max(0.5, zoom - 0.25))}>
          Uzaklaştır
        </button>
        <button
          onClick={() => {
            move({ x: 0, y: 0 });
            scale(1);
            select(root);
          }}
        >
          Merkeze dön
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      <svg
        viewBox="-290 -260 580 520"
        aria-label="İlişki haritası"
        tabIndex={0}
        onKeyDown={(e) => {
          const delta: Record<string, number[]> = {
            ArrowUp: [0, -30],
            ArrowDown: [0, 30],
            ArrowLeft: [-30, 0],
            ArrowRight: [30, 0],
          };
          const d = delta[e.key];
          if (d) {
            e.preventDefault();
            move({ x: pos.x + d[0], y: pos.y + d[1] });
          }
        }}
        onPointerDown={(e) => {
          const factor = 580 / e.currentTarget.clientWidth;
          drag.current = {
            x: e.clientX * factor - pos.x,
            y: e.clientY * factor - pos.y,
          };
          (e.target as Element).setPointerCapture(e.pointerId);
        }}
        onPointerMove={(e) => {
          if (drag.current) {
            const factor = 580 / e.currentTarget.clientWidth;
            move({
              x: e.clientX * factor - drag.current.x,
              y: e.clientY * factor - drag.current.y,
            });
          }
        }}
        onPointerCancel={() => (drag.current = null)}
        onPointerUp={() => (drag.current = null)}
      >
        <g transform={`translate(${pos.x} ${pos.y}) scale(${zoom})`}>
          <circle r={190} fill="none" stroke="#59665d" strokeDasharray="3 7" />
          {nodes.map(({ x, y, data }, i) => {
            const dx = Math.sin(x) * y,
              dy = -Math.cos(x) * y;
            return (
              <g key={i} onClick={() => select(data)}>
                <title>{data.name}</title>
                {i > 0 && (
                  <>
                    <line x2={dx} y2={dy} stroke="#92886f" />
                    <text x={dx * 0.57} y={dy * 0.57}>
                      {data.label.slice(0, 10)}
                    </text>
                  </>
                )}
                <circle
                  cx={dx}
                  cy={dy}
                  r={active.name === data.name ? 16 : 10}
                  fill={active.name === data.name ? "currentColor" : "#22282a"}
                  stroke="currentColor"
                  strokeWidth={3}
                />
                <text x={dx} y={dy + 38}>
                  {data.name.length > 15
                    ? data.name.slice(0, 14) + "…"
                    : data.name}
                </text>
              </g>
            );
          })}
        </g>
      </svg>
      <p role="status">
        <span className="badge">{statusLabel[center.status]}</span>
        {active.name}{" "}
        {active.id ? (
          <Link href={`/entities/${active.id}`}>Kaydı aç</Link>
        ) : (
          "Eşleşen kayıt yok"
        )}
      </p>
      <ul className="atlas-list">
        {root.children?.map((node, i) => (
          <li key={i}>
            <button onClick={() => select(node)}>{node.name}</button>{" "}
            {node.label}
          </li>
        ))}
      </ul>
      {page && !page.items.length && <p>Bu sayfada görünür ilişki yok.</p>}
      <div className="capture-actions">
        <button disabled={!offset} onClick={() => turn(offset - 12)}>
          Önceki ilişkiler
        </button>
        <button disabled={!page?.has_more} onClick={() => turn(offset + 12)}>
          Sonraki ilişkiler
        </button>
      </div>
    </section>
  );
}
