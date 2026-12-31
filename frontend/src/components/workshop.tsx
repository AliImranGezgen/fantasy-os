"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, type Auth } from "@/lib/api";
import {
  money,
  statusLabel,
  type Task,
  type Page,
  type Entity,
} from "@/lib/world";
import {
  VisualShelf,
  EvidenceList,
  visualError,
  type Artwork,
  type Evidence,
} from "./visual-common";

type Pick = { entity_id: string; name: string; status: string };
type Brief = {
  description: string;
  sources: Evidence[];
  inherited?: Evidence[];
  required_traits: string[];
  unknown_details: string[];
  conflicts: string[];
  assumptions: string[];
  estimate_micros: number;
  model: string;
  enabled: boolean;
  brief_hash: string;
};

function Search({
  selected,
  drafts,
  add,
}: {
  selected: Pick[];
  drafts: boolean;
  add: (entry: Pick) => void;
}) {
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<Page<Entity>>();
  const [error, setError] = useState("");
  const status = drafts ? "draft" : "canon";
  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => {
      const params = new URLSearchParams({
        q: query,
        status,
        limit: "5",
        offset: String(offset),
      });
      api<Page<Entity>>(`/v1/search?${params}`)
        .then((result) => {
          if (active) {
            setPage(result);
            setError("");
          }
        })
        .catch((e) => {
          if (active) setError(visualError(e));
        });
    }, 250);
    return () => {
      clearTimeout(timer);
      active = false;
    };
  }, [query, status, offset]);
  function turn(n: number) {
    setOffset(n);
    setPage(undefined);
    setError("");
  }
  return (
    <>
      <label>
        Varlık ara
        <input
          type="search"
          value={query}
          maxLength={200}
          placeholder="Ad veya takma ad"
          onChange={(e) => {
            setQuery(e.target.value);
            turn(0);
          }}
        />
      </label>
      {error ? (
        <p role="alert">{error}</p>
      ) : !page ? (
        <p role="status">Kayıtlar aranıyor…</p>
      ) : (
        <>
          {!page.items.length && <p>Bu aramaya uygun kayıt yok.</p>}
          <ul className="visual-search">
            {page.items
              .filter((e) => e.status === status)
              .map((e) => (
                <li key={e.id}>
                  <button
                    type="button"
                    disabled={
                      selected.length >= 5 ||
                      selected.some((s) => s.entity_id === e.id)
                    }
                    onClick={() =>
                      add({ entity_id: e.id, name: e.name, status: e.status })
                    }
                  >
                    <span>
                      {e.name}
                      <small>{e.path}</small>
                    </span>
                    <span aria-hidden="true">＋</span>
                  </button>
                </li>
              ))}
          </ul>
          {(offset > 0 || page.has_more) && (
            <div className="capture-actions">
              <button
                type="button"
                className="secondary"
                disabled={!offset}
                onClick={() => turn(offset - 5)}
              >
                Önceki
              </button>
              <button
                type="button"
                className="secondary"
                disabled={!page.has_more}
                onClick={() => turn(offset + 5)}
              >
                Sonraki
              </button>
            </div>
          )}
        </>
      )}
    </>
  );
}

function BriefNotes({ brief }: { brief: Brief }) {
  const notes: [string, string[]][] = [
    ["Gerekli özellikler", brief.required_traits],
    ["Bilinmeyen ayrıntılar", brief.unknown_details],
    ["Çelişkiler", brief.conflicts],
    ["Varsayımlar", brief.assumptions],
  ];
  return (
    <>
      <h2>Görsel planı</h2>
      <p className="prose-preserve">{brief.description}</p>
      <EvidenceList sources={brief.sources} />
      {!!brief.inherited?.length && (
        <details>
          <summary>Referansların kaynak sürümleri</summary>
          <EvidenceList sources={brief.inherited} />
        </details>
      )}
      {notes.map(
        ([label, items]) =>
          items.length > 0 && (
            <section key={label}>
              <h3>{label}</h3>
              {items.map((item, i) => (
                <p key={i}>{item}</p>
              ))}
            </section>
          ),
      )}
      <p className="spending">
        Tahmini tutar <strong>{money(brief.estimate_micros)}</strong> ·{" "}
        {brief.model} · 1 görsel
      </p>
      {brief.enabled ? (
        <p>
          Üretimi başlatınca isteğiniz, kaynak alıntıları ve seçtiğiniz
          referanslar OpenAI’a gönderilir. Tutarlılık garanti edilmez.
        </p>
      ) : (
        <p role="status">
          Görsel sağlayıcısı kapalı. Planı inceleyebilirsiniz.
        </p>
      )}
    </>
  );
}

function Landscape() {
  return (
    <svg
      className="visual-horizon"
      aria-hidden="true"
      viewBox="0 0 520 92"
      fill="none"
      stroke="currentColor"
      strokeLinejoin="round"
    >
      <circle cx="377" cy="44" r="24" />
      <circle cx="377" cy="44" r="33" strokeDasharray="1 6" />
      <path
        d="M0 78 86 52 134 73 210 42 238 56 265 40 289 48 318 21 344 52 367 64 408 37 431 52 452 31 520 76V92H0Z"
        fill="#22282a"
      />
      <path d="m241 64 77-43-14 29 14-12 10 7-10-24M354 72l54-35-9 19 12-8 4 9M426 66l26-35-3 20 9 8" />
      <path
        d="M0 91 154 59l21-9v-17l5-18 5 18v8h6v-14l4-7 4 7v17l17 15 41 20 22-9 21 4 37-10 37 15 79-14 67 15V92H0Z"
        fill="#22282a"
      />
      <path d="M176 35h9m7-6h7m-19 10v7m-24 19 31-12 26 12m-126 26 104-26-20 18 21-9 39 17m41-1 62-20-25 21m94-1 52-20 30 10" />
    </svg>
  );
}

const sizes = ["1024x1024", "1536x1024", "1024x1536"];
const qualities: Record<string, string> = {
  low: "Düşük",
  medium: "Orta",
  high: "Yüksek",
};
export function Workshop({
  auth,
  image,
  idea,
}: {
  auth: Auth;
  image?: Artwork;
  idea?: Task;
}) {
  const router = useRouter();
  const [original, setOriginal] = useState(
    image?.original ?? idea?.original ?? "",
  );
  const [quality, setQuality] = useState(
    image?.quality && Object.hasOwn(qualities, image.quality)
      ? image.quality
      : "medium",
  );
  const [size, setSize] = useState(
    image && sizes.includes(image.size) ? image.size : sizes[0],
  );
  const [format, setFormat] = useState(image?.format || "png");
  const [drafts, setDrafts] = useState(false);
  const [selected, setSelected] = useState<Pick[]>(() =>
    (image?.sources ?? idea?.sources ?? [])
      .filter((s) => s.status === "canon" && s.entity_id)
      .slice(0, 5)
      .map((s) => ({
        entity_id: s.entity_id!,
        name: s.name || s.entity_id!,
        status: "canon",
      })),
  );
  const [refs, setRefs] = useState<Artwork[]>([]);
  const [focus, setFocus] = useState("");
  const [file, setFile] = useState<{ data: File; key: string }>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [plan, setPlan] = useState<{ brief: Brief; key: string }>();
  const target = focus || selected[0]?.entity_id;
  const headers = { "X-CSRF-Token": auth.csrf_token };
  const body = {
    original,
    entity_ids: selected.map((s) => s.entity_id),
    reference_ids: refs.map((r) => r.id),
    include_drafts: drafts,
    size,
    quality,
    format,
  };
  function reset() {
    setPlan(undefined);
    setError("");
  }
  function select(entries: Pick[]) {
    reset();
    setSelected(entries);
    setFocus("");
    setRefs(
      refs.filter((r) =>
        entries.some((s) => r.entity_ids.includes(s.entity_id)),
      ),
    );
    if (file) setFile({ ...file, key: crypto.randomUUID() });
  }
  async function request(action: "brief" | "generate" | "upload") {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      if (action === "brief") {
        const brief = await api<Brief>("/v1/images/brief", {
          method: "POST",
          headers,
          body: JSON.stringify(body),
        });
        setPlan({
          brief,
          key:
            plan?.brief.brief_hash === brief.brief_hash
              ? plan.key
              : crypto.randomUUID(),
        });
        setBusy(false);
      } else if (action === "generate" && plan) {
        const job = await api<Task>("/v1/images/generate", {
          method: "POST",
          headers,
          body: JSON.stringify({
            ...body,
            brief_hash: plan.brief.brief_hash,
            request_key: plan.key,
          }),
        });
        router.push(`/tasks/${job.task_id}`);
      } else if (action === "upload" && file) {
        const params = new URLSearchParams();
        body.entity_ids.forEach((id) => params.append("entity_ids", id));
        const item = await api<Artwork>(`/v1/images/upload?${params}`, {
          method: "POST",
          headers: {
            ...headers,
            "Content-Type": file.data.type,
            "Idempotency-Key": file.key,
          },
          body: file.data,
        });
        router.push(`/gallery?id=${item.id}`);
      }
    } catch (e) {
      setError(visualError(e));
      setBusy(false);
    }
  }
  return (
    <>
      <h1>Görsel Atölyesi</h1>
      <p className="atlas-intro">
        Sahneyi tarif edin, atlasınızdan kaynak seçin. Planı ücretsiz inceleyin.{" "}
        <Link href="/gallery">Görsel Galerisi</Link>
      </p>
      {image && (
        <p>
          Yeni bir üretim ayrıca ücretlendirilir. Kanon kaynaklarını kontrol
          edin ve kullanacağınız referansları yeniden seçin.
        </p>
      )}
      <fieldset disabled={busy}>
        <div className="writing-desk">
          <label htmlFor="image-request">Nasıl bir görsel istiyorsunuz?</label>
          <textarea
            id="image-request"
            placeholder="Sis çekilirken limanı kuşbakışı göster…"
            maxLength={1500}
            value={original}
            onChange={(e) => {
              reset();
              setOriginal(e.target.value);
            }}
          />
          <Landscape />
        </div>
        <div className="atlas-filters">
          <label>
            Boyut
            <select
              value={size}
              onChange={(e) => {
                reset();
                setSize(e.target.value);
              }}
            >
              {sizes.map((s) => (
                <option key={s} value={s}>
                  {s.replace("x", " × ")}
                </option>
              ))}
            </select>
          </label>
          <label>
            Kalite
            <select
              value={quality}
              onChange={(e) => {
                reset();
                setQuality(e.target.value);
              }}
            >
              {Object.entries(qualities).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Biçim
            <select
              value={format}
              onChange={(e) => {
                reset();
                setFormat(e.target.value);
              }}
            >
              {["png", "jpeg", "webp"].map((f) => (
                <option key={f} value={f}>
                  {f.toUpperCase()}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="diff">
          <section>
            <h2>Kaynaklar ({selected.length}/5)</h2>
            <div className="visual-actions">
              {selected.map((s) => (
                <button
                  key={s.entity_id}
                  className="secondary"
                  aria-label={s.name + " kaynağını kaldır"}
                  onClick={() =>
                    select(selected.filter((t) => t.entity_id !== s.entity_id))
                  }
                >
                  {s.name} · {statusLabel[s.status]} ×
                </button>
              ))}
            </div>
            <label className="visual-drafts">
              <input
                type="checkbox"
                checked={drafts}
                onChange={(e) => {
                  setDrafts(e.target.checked);
                  select(selected.filter((s) => s.status === "canon"));
                }}
              />
              Taslaklarda ara ve seçilenleri kullan
            </label>
            <Search
              key={String(drafts)}
              selected={selected}
              drafts={drafts}
              add={(s) => select([...selected, s])}
            />
          </section>
          <section>
            <h2>Referans Görseller ({refs.length}/2)</h2>
            {!target ? (
              <p className="muted">
                Onaylı referansları görmek veya dosya yüklemek için önce bir
                kaynak seçin.
              </p>
            ) : (
              <>
                <p>Referans seçerseniz görsel, isteğinize göre düzenlenir.</p>
                {refs.map((r) => (
                  <button
                    key={r.id}
                    className="secondary"
                    onClick={() => {
                      reset();
                      setRefs(refs.filter((t) => t.id !== r.id));
                    }}
                  >
                    Kaldır · {r.sources.map((s) => s.name).join(", ")}
                  </button>
                ))}
                {selected.length > 1 && (
                  <label>
                    Kayıt
                    <select
                      value={target}
                      onChange={(e) => setFocus(e.target.value)}
                    >
                      {selected.map((s) => (
                        <option value={s.entity_id} key={s.entity_id}>
                          {s.name}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                <VisualShelf
                  key={target}
                  entity={target}
                  selected={body.reference_ids}
                  pick={(r) => {
                    reset();
                    setRefs(
                      refs.some((t) => t.id === r.id)
                        ? refs.filter((t) => t.id !== r.id)
                        : [...refs, r],
                    );
                  }}
                />
                {selected.every((s) => s.status === "canon") ? (
                  <details>
                    <summary>Referans yükle</summary>
                    <p>
                      Dosya seçili kayıtlara taslak olarak eklenir. En fazla 6
                      MiB.
                    </p>
                    <label>
                      PNG, JPEG veya WebP
                      <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        onChange={(e) => {
                          const data = e.target.files?.[0];
                          setFile(
                            data
                              ? { data, key: crypto.randomUUID() }
                              : undefined,
                          );
                        }}
                      />
                    </label>
                    {file && file.data.size > 6 * 1024 * 1024 && (
                      <p role="alert">Dosya çok büyük.</p>
                    )}
                    <button
                      disabled={!file || file.data.size > 6 * 1024 * 1024}
                      onClick={() => request("upload")}
                    >
                      Taslak olarak yükle
                    </button>
                  </details>
                ) : (
                  <p>Referans yüklemek için yalnızca kanon kayıtları seçin.</p>
                )}
              </>
            )}
          </section>
        </div>
        {original.length > 1500 && (
          <p role="alert">İsteğinizi 1500 karaktere kısaltın.</p>
        )}
        <button
          disabled={
            !original.trim() || original.length > 1500 || !selected.length
          }
          onClick={() => request("brief")}
        >
          Planı hazırla
        </button>
        {plan && (
          <div aria-live="polite">
            <BriefNotes brief={plan.brief} />
            <button
              disabled={!plan.brief.enabled}
              onClick={() => request("generate")}
            >
              {image ? "Yeniden üret" : "Görsel üret"} ·{" "}
              {money(plan.brief.estimate_micros)}
            </button>
          </div>
        )}
      </fieldset>
      {busy && <p role="status">İstek iletiliyor…</p>}
      {error && <p role="alert">{error}</p>}
    </>
  );
}
