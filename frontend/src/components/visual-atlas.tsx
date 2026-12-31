"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { api, type Auth } from "@/lib/api";
import { date, money, statusLabel, type Task } from "@/lib/world";
import { Workshop } from "./workshop";

import {
  type Artwork,
  EvidenceList,
  Photo,
  VisualShelf,
  visualError,
} from "./visual-common";

function Review({ auth, initial }: { auth: Auth; initial: Artwork }) {
  const [image, setImage] = useState(initial);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const draftSource = image.sources.some((s) => s.status !== "canon");
  const [loaded, setLoaded] = useState(false);
  const [showComparison, setShowComparison] = useState(false);
  const [compare, setCompare] = useState<Artwork>();
  async function decide(decision: "approve" | "reject") {
    setBusy(true);
    setError("");
    try {
      const result = await api<Artwork>(`/v1/images/${image.id}/decision`, {
        method: "POST",
        headers: { "X-CSRF-Token": auth.csrf_token },
        body: JSON.stringify({ decision, proposal_hash: image.proposal_hash }),
      });
      setImage(result);
    } catch (e) {
      setError(visualError(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <h1>Görsel İnceleme</h1>
      <Link href="/gallery">Görsel Galerisi</Link>
      <div className="light-table">
        <figure
          onLoad={() => setLoaded(true)}
          onError={() => setError("Görsel açılamadı. Galeriyi yenileyin.")}
        >
          <Photo image={image} />
          <figcaption>
            <span className="badge" data-status={image.status}>
              {statusLabel[image.status]}
            </span>
            {date(image.created_at)}
          </figcaption>
        </figure>
        {compare && (
          <figure>
            <Photo image={compare} />
            <figcaption>Referans · {date(compare.created_at)}</figcaption>
          </figure>
        )}
      </div>
      <div className="visual-actions">
        <a download href={`/api/v1/images/${image.id}/media?download=true`}>
          Görseli indir
        </a>
        <a
          href={`obsidian://open?vault=${encodeURIComponent(auth.user.id)}&file=${encodeURIComponent(image.path)}`}
        >
          Obsidian’da aç
        </a>
        <Link href={`/images?from=${image.id}`}>Yeniden üretime hazırla</Link>
      </div>
      <details onToggle={(e) => setShowComparison(e.currentTarget.open)}>
        <summary>Referansla karşılaştır</summary>
        {compare && (
          <button className="secondary" onClick={() => setCompare(undefined)}>
            Karşılaştırmayı bitir
          </button>
        )}
        {showComparison && (
          <VisualShelf
            pick={(img) => setCompare(compare?.id === img.id ? undefined : img)}
            selected={compare ? [compare.id] : []}
          />
        )}
      </details>
      <p className="prose-preserve">{image.original}</p>
      <p>
        {image.width} × {image.height} · {image.format.toUpperCase()} ·{" "}
        {image.model || "Yükleme"} ·{" "}
        {image.cost_confirmed === false ? "Ayrılan tutar " : ""}
        {money(image.cost_micros)}
      </p>
      {image.prompt && (
        <details>
          <summary>Üretim komutu</summary>
          <pre>{image.prompt}</pre>
        </details>
      )}
      {image.reference_ids.map((id, i) => (
        <p key={id}>
          <Link href={`/gallery?id=${id}`}>Kullanılan referans {i + 1}</Link>
        </p>
      ))}
      <h2>Kaynaklar</h2>
      <EvidenceList sources={image.sources} />
      {!!image.inherited?.length && (
        <details>
          <summary>Referansların kaynak sürümleri</summary>
          <EvidenceList sources={image.inherited} />
        </details>
      )}
      <h2>Görsel Onayları</h2>
      <p>Dosya özeti (SHA-256) · {image.checksum}</p>
      <p role="status">
        {image.status === "stale"
          ? "Kaynaklar değişti. Güncel kayıtlarla yeniden inceleyin."
          : statusLabel[image.status]}
      </p>
      {error && <p role="alert">{error}</p>}
      {image.status === "draft" && (
        <>
          <p>
            Onay, yalnızca bu dosyayı ve gösterilen kaynak sürümlerini kapsar.
            Metinler değişmez.
          </p>
          {draftSource && (
            <p>
              Taslak kaynaklardan üretilen görseller kanon olamaz. Önce
              kaynakları onaylayın ve güncel sürümlerle yeniden üretin.
            </p>
          )}
          <div className="visual-actions">
            <button
              disabled={busy || !loaded || draftSource}
              onClick={() => decide("approve")}
            >
              Görseli kanon olarak onayla
            </button>
            <button
              className="secondary"
              disabled={busy}
              onClick={() => decide("reject")}
            >
              Reddet
            </button>
          </div>
        </>
      )}
    </>
  );
}

function LoadVisual({
  auth,
  id,
  task,
  review,
}: {
  auth: Auth;
  id: string;
  task: boolean;
  review: boolean;
}) {
  const [image, setImage] = useState<Artwork>();
  const [idea, setIdea] = useState<Task>();
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    const read = task
      ? api<Task>(`/v1/tasks/${id}`).then((data) => {
          if (active) setIdea(data);
        })
      : api<Artwork>(`/v1/images/${id}`).then((data) => {
          if (active) setImage(data);
        });
    read.catch((e) => {
      if (active) setError(visualError(e));
    });
    return () => {
      active = false;
    };
  }, [task, id]);
  if (error) return <p role="alert">{error}</p>;
  if (image && review) return <Review auth={auth} initial={image} />;
  if (image || idea) return <Workshop auth={auth} image={image} idea={idea} />;
  return <p role="status">Kayıt yükleniyor…</p>;
}

export function VisualAtlas({
  auth,
  gallery,
}: {
  auth: Auth;
  gallery: boolean;
}) {
  const params = useSearchParams();
  const task = !gallery && params.has("task");
  const id = params.get(gallery ? "id" : task ? "task" : "from");
  if (id && !/^[a-f0-9-]{36}$/i.test(id))
    return <p role="alert">Geçersiz kayıt.</p>;
  return (
    <div className="visual-atlas">
      {id ? (
        <LoadVisual
          key={String(task) + String(gallery) + id}
          auth={auth}
          id={id}
          task={task}
          review={gallery}
        />
      ) : gallery ? (
        <>
          <h1>Görsel Galerisi</h1>
          <p className="atlas-intro">
            Görseli açarak kaynakları karşılaştırın ve taslakları inceleyin.
          </p>
          <Link href="/images">Görsel Atölyesi</Link>
          <VisualShelf />
        </>
      ) : (
        <Workshop auth={auth} />
      )}
    </div>
  );
}
