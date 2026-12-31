"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import dynamic from "next/dynamic";
import { useSearchParams } from "next/navigation";
import { api } from "@/lib/api";
import {
  message,
  statusLabel,
  typeLabel,
  type Entity,
  type Page,
} from "@/lib/world";
const SearchGraph = dynamic(() => import("./graph"));
export function Encyclopedia({
  search = false,
  graph = false,
}: {
  search?: boolean;
  graph?: boolean;
}) {
  const params = useSearchParams(),
    initial = params.get("status") ?? "";
  const [q, setQ] = useState(params.get("q")?.slice(0, 200) ?? ""),
    [status, setStatus] = useState(
      ["draft", "proposed", "deprecated"].includes(initial) ? initial : "canon",
    ),
    [type, setType] = useState(""),
    [offset, setOffset] = useState(0),
    [data, setData] = useState<Page<Entity>>({ items: [], has_more: false }),
    [error, setError] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    const timer = setTimeout(() => {
      const query = new URLSearchParams({
        q,
        status,
        limit: "20",
        offset: String(offset),
      });
      if (type) query.set("type", type);
      void api<Page<Entity>>(`/v1/search?${query}`, { signal: abort.signal })
        .then((d) => {
          if (abort.signal.aborted) return;
          setData(d);
          setError("");
        })
        .catch((e) => {
          if (!abort.signal.aborted) setError(message(e));
        });
    }, 250);
    return () => {
      clearTimeout(timer);
      abort.abort();
    };
  }, [q, status, type, offset]);
  return (
    <>
      <h1>
        {graph
          ? "İlişki atlası"
          : search
            ? "Evren araması"
            : "Dünya ansiklopedisi"}
      </h1>
      <p className="atlas-intro">
        Adlar, takma adlar ve kaynaklar üzerinden dünyanızı keşfedin.
      </p>
      <div className="atlas-filters">
        <label>
          Aranacak metin
          <input
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setOffset(0);
            }}
            maxLength={200}
          />
        </label>
        <label>
          Kayıt durumu
          <select
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setOffset(0);
            }}
          >
            {["canon", "draft", "proposed", "deprecated"].map((s) => (
              <option key={s} value={s}>
                {statusLabel[s]}
              </option>
            ))}
          </select>
        </label>
        <label>
          Varlık türü
          <select
            value={type}
            onChange={(e) => {
              setType(e.target.value);
              setOffset(0);
            }}
          >
            <option value="">Tüm türler</option>
            {Object.entries(typeLabel).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
      </div>
      {error && <p role="alert">{error}</p>}
      {graph ? (
        <SearchGraph
          key={status}
          entities={data.items.filter((item) => item.status === status)}
        />
      ) : (
        <ul className="atlas-list">
          {data.items
            .filter((item) => item.status === status)
            .map((item) => (
              <li key={item.id}>
                <span className="badge" data-status={item.status}>
                  {statusLabel[item.status]}
                </span>
                <Link href={`/entities/${item.id}`}>{item.name}</Link>
                <p>
                  {typeLabel[item.type] ?? item.type} · {item.path}
                </p>
              </li>
            ))}
        </ul>
      )}
      {!data.items.length && !error && <p>Bu filtrelerle kayıt bulunamadı.</p>}
      <div className="capture-actions">
        <button
          disabled={!offset}
          onClick={() => setOffset(Math.max(0, offset - 20))}
        >
          Önceki sayfa
        </button>
        <button
          disabled={!data.has_more}
          onClick={() => setOffset(offset + 20)}
        >
          Sonraki sayfa
        </button>
      </div>
    </>
  );
}
