"use client";

import { useEffect, useState } from "react";
import Link from "next/link";

import { api, ApiError } from "@/lib/api";
import { date, statusLabel, type Page } from "@/lib/world";

export type Evidence = {
  entity_id: string;
  name: string;
  path: string;
  revision: string;
  checksum: string;
  status: string;
  passage?: string;
};
export type Artwork = {
  id: string;
  entity_ids: string[];
  original: string;
  prompt: string;
  provider: string;
  model: string;
  sources: Evidence[];
  inherited?: Evidence[];
  cost_confirmed?: boolean;
  reference_ids: string[];
  created_at: string;
  checksum: string;
  width: number;
  height: number;
  format: string;
  cost_micros: number;
  status: string;
  proposal_hash: string;
  path: string;
  quality: string;
  size: string;
};

export function visualError(e: unknown) {
  if (e instanceof ApiError && e.status) return e.message;
  return "Bağlantı kesildi. Devam etmeden önce görev geçmişini ve galeriyi kontrol edin.";
}

export function EvidenceList({ sources }: { sources: Evidence[] }) {
  return (
    <ul className="atlas-list">
      {sources.map((s) => (
        <li key={s.entity_id}>
          <Link href={`/entities/${s.entity_id}`}>{s.name}</Link>
          <span className="badge" data-status={s.status}>
            {statusLabel[s.status]}
          </span>
          {s.passage && (
            <blockquote className="prose-preserve">{s.passage}</blockquote>
          )}
          <details>
            <summary>Kaynak sürümü</summary>
            <p>{s.path}</p>
            <p>Sürüm {s.revision}</p>
            <p>SHA-256 {s.checksum}</p>
          </details>
        </li>
      ))}
    </ul>
  );
}

export function Photo({
  image,
  small = false,
}: {
  image: Artwork;
  small?: boolean;
}) {
  // Private media uses the signed-in user's cookie. Do not send it through Next Image.
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={`/api/v1/images/${image.id}/media${small ? "?thumbnail=true" : ""}`}
      alt={image.original || image.sources.map((s) => s.name).join(", ")}
      loading={small ? "lazy" : "eager"}
      decoding="async"
      width={image.width}
      height={image.height}
    />
  );
}

type GalleryPage = Page<Artwork> & {
  storage?: { used_bytes: number; limit_bytes: number; free_bytes: number };
};
export function VisualShelf({
  pick,
  entity,
  selected = [],
}: {
  pick?: (image: Artwork) => void;
  entity?: string;
  selected?: string[];
}) {
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<GalleryPage>();
  const [error, setError] = useState("");
  const approved = !!pick;
  useEffect(() => {
    let active = true;
    const filter = new URLSearchParams({
      limit: "12",
      offset: String(offset),
      approved: String(approved),
    });
    if (entity) filter.set("entity_id", entity);
    api<GalleryPage>(`/v1/images?${filter}`)
      .then((page) => {
        if (active) setData(page);
      })
      .catch((e) => {
        if (active) setError(visualError(e));
      });
    return () => {
      active = false;
    };
  }, [offset, approved, entity]);
  function turn(n: number) {
    setData(undefined);
    setError("");
    setOffset(n);
  }
  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p role="status">Görseller yükleniyor…</p>;
  return (
    <>
      {!data.items.length && (
        <p className="muted">
          {pick
            ? "Bu kayıt için onaylanmış referans bulunamadı."
            : "Henüz görsel yok. Atölyeden bir referans yükleyebilir veya ilk görselinizi hazırlayabilirsiniz."}
        </p>
      )}
      {!approved && data.storage && (
        <p className="muted">
          Görsel alanı · {Math.ceil(data.storage.used_bytes / 1048576)} /{" "}
          {Math.floor(data.storage.limit_bytes / 1048576)} MiB
        </p>
      )}
      <ul className="contact-sheet">
        {data.items.map((image) => {
          const checked = selected.includes(image.id);
          const thumb = (
            <>
              <Photo image={image} small />
              <span>{image.sources.map((s) => s.name).join(", ")}</span>
            </>
          );
          return (
            <li key={image.id}>
              {pick ? (
                <button
                  type="button"
                  className="secondary"
                  onClick={() => pick(image)}
                  aria-pressed={checked}
                  disabled={!checked && selected.length >= 2}
                >
                  {thumb}
                  {checked ? "Seçildi" : "Referans seç"}
                </button>
              ) : (
                <Link href={`/gallery?id=${image.id}`}>{thumb}</Link>
              )}
              <span className="badge" data-status={image.status}>
                {statusLabel[image.status]}
              </span>
              <small>{date(image.created_at)}</small>
            </li>
          );
        })}
      </ul>
      {(offset > 0 || data.has_more) && (
        <div className="capture-actions">
          <button
            type="button"
            disabled={!offset}
            onClick={() => turn(offset - 12)}
          >
            Önceki
          </button>
          <span>Sayfa {offset / 12 + 1}</span>
          <button
            type="button"
            disabled={!data.has_more}
            onClick={() => turn(offset + 12)}
          >
            Sonraki
          </button>
        </div>
      )}
    </>
  );
}
