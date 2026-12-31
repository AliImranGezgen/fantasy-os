"use client";
import Link from "next/link";
import { useEffect, useState, useRef } from "react";
import { api, ApiError, type Auth } from "@/lib/api";
import {
  date,
  message,
  money,
  statusLabel,
  markdownBody,
  type Approval,
  type Page,
  type Task,
} from "@/lib/world";
import { TaskDetail } from "./task-detail";
export function History() {
  const [data, setData] = useState<
      Page<{ task_id: string; status: string; created_at: string }>
    >({ items: [], has_more: false }),
    [offset, setOffset] = useState(0),
    [error, setError] = useState("");
  useEffect(() => {
    let alive = true;
    api<typeof data>(`/v1/tasks?limit=20&offset=${offset}`)
      .then((d) => {
        if (alive) setData(d);
      })
      .catch((e) => {
        if (alive) setError(message(e));
      });
    return () => {
      alive = false;
    };
  }, [offset]);
  return (
    <>
      <h1>Fikir geçmişi</h1>
      {error && <p role="alert">{error}</p>}
      <ul className="atlas-list">
        {data.items.map((t) => (
          <li key={t.task_id}>
            <Link href={`/tasks/${t.task_id}`}>{date(t.created_at)}</Link>
            <span className="badge">{statusLabel[t.status] ?? t.status}</span>
          </li>
        ))}
      </ul>
      {!data.items.length && <p>Henüz kaydedilmiş fikir yok.</p>}
      <Pager offset={offset} more={data.has_more} change={setOffset} />
    </>
  );
}
export function Pager({
  offset,
  more,
  change,
}: {
  offset: number;
  more: boolean;
  change: (n: number) => void;
}) {
  if (!offset && !more) return null;
  return (
    <div className="capture-actions">
      <button
        disabled={!offset}
        onClick={() => change(Math.max(0, offset - 20))}
      >
        Önceki
      </button>
      <span>Sayfa {offset / 20 + 1}</span>
      <button disabled={!more} onClick={() => change(offset + 20)}>
        Sonraki
      </button>
    </div>
  );
}
export function Approvals({ auth }: { auth: Auth }) {
  const retry = useRef<{ text: string; id: string; key: string } | null>(null);
  const [data, setData] = useState<Page<Approval>>({
      items: [],
      has_more: false,
    }),
    [offset, setOffset] = useState(0),
    [selected, setSelected] = useState<Approval | null>(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [revision, setRevision] = useState("");
  useEffect(() => {
    let alive = true;
    api<Page<Approval>>(`/v1/approvals?limit=20&offset=${offset}`)
      .then((d) => {
        if (alive) setData(d);
      })
      .catch((e) => setError(message(e)));
    return () => {
      alive = false;
    };
  }, [offset]);
  async function decide(decision: string) {
    if (!selected) return;
    setBusy(true);
    setError("");
    try {
      await api(`/v1/approvals/${selected.id}/decision`, {
        method: "POST",
        headers: { "X-CSRF-Token": auth.csrf_token },
        body: JSON.stringify({
          decision,
          proposal_hash: selected.proposal_hash,
        }),
      });
      setData((d) => ({
        ...d,
        items: d.items.map((a) =>
          a.id === selected.id
            ? { ...a, status: decision === "approve" ? "approved" : "rejected" }
            : a,
        ),
      }));
      setSelected(null);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setSelected({ ...selected, status: "stale" });
        setData((d) => ({
          ...d,
          items: d.items.map((a) =>
            a.id === selected.id ? { ...a, status: "stale" } : a,
          ),
        }));
      }
      setError(
        `Karar kaydedilemedi. Sürüm değişmiş veya işlem çakışmış olabilir: ${message(e)}`,
      );
    } finally {
      setBusy(false);
    }
  }
  async function revise() {
    if (!selected || !revision.trim() || busy) return;
    const creation = selected.creation;
    if (
      selected.proposal.operation === "create" &&
      (!creation?.name?.trim() || !creation.entity_type?.trim())
    ) {
      setError(
        "Önerinin adı veya türü doğrulanamadı. Yeni inceleme başlatılmadı.",
      );
      return;
    }
    if (retry.current?.id !== selected.id || retry.current.text !== revision)
      retry.current = {
        text: revision,
        id: selected.id,
        key: crypto.randomUUID(),
      };
    setBusy(true);
    try {
      const task = await api<Task>("/v1/ideas", {
        method: "POST",
        headers: { "X-CSRF-Token": auth.csrf_token },
        body: JSON.stringify({
          text: revision,
          idempotency_key: retry.current.key,
          ...(selected.proposal.operation === "update"
            ? {
                intent: "update",
                target_entity_id: selected.proposal.entity_id,
                requested_status: selected.proposal.status,
              }
            : {
                intent: "create",
                requested_status: "proposed",
                name: creation?.name,
                entity_type: creation?.entity_type,
              }),
        }),
      });
      retry.current = null;
      setRevision("");
      setError(
        `Yeni öneri oluşturuldu: ${task.task_id}. Önceki onay kararı değiştirilmedi.`,
      );
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <h1>Onay merkezi</h1>
      <p>Kanon değişikliklerini kaynakları ve tam sürümüyle inceleyin.</p>
      {error && <p role="alert">{error}</p>}
      <ul className="atlas-list">
        {data.items.map((a) => (
          <li key={a.id}>
            <button
              disabled={busy}
              onClick={() => {
                setError("");
                setSelected(a);
                setRevision(markdownBody(a.proposal.after));
              }}
            >
              Öneriyi incele
            </button>{" "}
            {markdownBody(a.proposal.after).slice(0, 70)}{" "}
            <span className="badge">{statusLabel[a.status] ?? a.status}</span>
          </li>
        ))}
      </ul>
      {!data.items.length && <p>Bekleyen öneri yok.</p>}
      <Pager offset={offset} more={data.has_more} change={setOffset} />
      {selected && (
        <section aria-label="Öneri ayrıntıları">
          <TaskDetail
            embedded
            key={selected.id}
            id={selected.task_id}
            auth={auth}
          />
          <h2>Önce / sonra</h2>
          <p>
            {selected.proposal.operation === "create"
              ? "Yeni kayıt"
              : "Güncelleme"}{" "}
            · {statusLabel[selected.proposal.status]} ·{" "}
            {selected.proposal.entity_id}
          </p>
          <p>Sürüm: {selected.proposal.expected_revision ?? "Yeni kayıt"}</p>
          <div className="diff">
            <section>
              <h3>Önce</h3>
              <pre>{selected.proposal.before || "Yeni kayıt"}</pre>
            </section>
            <section>
              <h3>Önerilen</h3>
              <pre>{selected.proposal.after}</pre>
            </section>
          </div>
          {selected.status === "pending" && (
            <div className="capture-actions">
              <button disabled={busy} onClick={() => void decide("approve")}>
                Onayla
              </button>
              <button disabled={busy} onClick={() => void decide("reject")}>
                Reddet
              </button>
            </div>
          )}
          {revision.length > 12000 && (
            <p role="alert">Yeni metin en fazla 12.000 karakter olabilir.</p>
          )}
          <label htmlFor="revision">Yeni öneri olarak düzenle</label>
          <textarea
            id="revision"
            maxLength={12000}
            value={revision}
            onChange={(e) => setRevision(e.target.value)}
          />
          <button
            disabled={busy || !revision.trim() || revision.length > 12000}
            onClick={() => void revise()}
          >
            Yeni incelemeye gönder
          </button>
          <p className="muted">
            Bu işlem yeni bir fikir oluşturur. Mevcut onayı geçersiz kılmaz veya
            otomatik onaylamaz.
          </p>
        </section>
      )}
    </>
  );
}
type TimelineItem = {
  id: string;
  name: string;
  type: string;
  status: string;
  path: string;
  revision: string;
  chronology: {
    calendar?: string;
    label?: string;
    start_label?: string;
    end_label?: string;
    sort_order?: number;
  } | null;
};
export function Timeline() {
  const [status, setStatus] = useState("canon"),
    [offset, setOffset] = useState(0),
    [data, setData] = useState<Page<TimelineItem>>({
      items: [],
      has_more: false,
    }),
    [error, setError] = useState("");
  useEffect(() => {
    let alive = true;
    api<Page<TimelineItem>>(
      `/v1/timeline?status=${status}&limit=20&offset=${offset}`,
    )
      .then((d) => {
        if (alive) setData(d);
      })
      .catch((e) => setError(message(e)));
    return () => {
      alive = false;
    };
  }, [status, offset]);
  return (
    <>
      <h1>Zaman çizelgesi</h1>
      <StatusFilter
        value={status}
        change={(s) => {
          setStatus(s);
          setOffset(0);
        }}
      />
      {error && <p role="alert">{error}</p>}
      <ol className="atlas-list timeline">
        {data.items
          .filter((item) => item.status === status)
          .map((item) => (
            <li key={item.id}>
              <p>
                {item.chronology?.label ||
                  item.chronology?.start_label ||
                  "Tarih bilinmiyor"}
                {item.chronology?.end_label &&
                  ` — ${item.chronology.end_label}`}
              </p>
              <Link href={`/entities/${item.id}`}>{item.name}</Link>
              <p className="muted">
                {item.chronology?.calendar ?? "Takvim belirtilmedi"}{" "}
                {item.chronology?.sort_order == null && "· Sırası bilinmiyor"} ·{" "}
                {item.path}
              </p>
            </li>
          ))}
      </ol>
      {!data.items.length && (
        <p>
          Bu durumda zaman kaydı yok. Tarihler yalnızca yazara ait metadata
          üzerinden gösterilir.
        </p>
      )}
      <Pager offset={offset} more={data.has_more} change={setOffset} />
    </>
  );
}
export function StatusFilter({
  value,
  change,
}: {
  value: string;
  change: (s: string) => void;
}) {
  return (
    <label>
      İçerik durumu{" "}
      <select value={value} onChange={(e) => change(e.target.value)}>
        {["canon", "draft", "proposed", "deprecated"].map((s) => (
          <option key={s} value={s}>
            {statusLabel[s]}
          </option>
        ))}
      </select>
    </label>
  );
}
export function Settings({ auth }: { auth: Auth }) {
  const [notice, setNotice] = useState("");
  function changeTextSize(large: boolean) {
    try {
      localStorage.setItem("large-manuscript", String(large));
      setNotice(large ? "Büyük metin seçildi." : "Normal metin seçildi.");
    } catch {
      setNotice("Tarayıcı bu ayarı kaydedemedi.");
    }
  }
  return (
    <>
      <h1>Hesap ve uygulama ayarları</h1>
      <dl>
        <dt>Yazar</dt>
        <dd>{auth.user.display_name}</dd>
        <dt>E-posta</dt>
        <dd>{auth.user.email}</dd>
        <dt>Arayüz dili</dt>
        <dd>Türkçe</dd>
      </dl>
      <h2>Ansiklopedi yazı boyutu</h2>
      <p>Bu cihazdaki tüm hesaplar için geçerlidir.</p>
      <div className="capture-actions">
        <button onClick={() => changeTextSize(false)}>Normal metin</button>
        <button onClick={() => changeTextSize(true)}>Büyük metin</button>
      </div>
      <p role="status">{notice}</p>
      <h2>Cihazdaki özel kayıtlar</h2>
      <p>
        Taslaklar hesaba ayrılmış, tarayıcıda şifrelenmiş kayıtlardır. Çıkış
        yapmak onları silmez. Aynı tarayıcı profilini kullanan kişiler veya
        zararlı sayfa kodu bu korumayı aşabilir; paylaşılan cihazlarda dikkatli
        olun.
      </p>
      <p>
        Tarayıcı verilerini silmek veya cihaz depolamasının boşaltılması
        gönderilmemiş fikirleri silebilir. Önemli metinlerinizi ayrıca
        yedekleyin.
      </p>
      <h2>Kurulum</h2>
      <p>
        Tarayıcınız destekliyorsa menüden “Ana ekrana ekle” seçeneğini kullanın.
        Mikrofon izinleri tarayıcı ve işletim sistemine göre değişir. Uygulama
        kapalıyken gönderim garantisi yoktur.
      </p>
    </>
  );
}
type IndexState = { status: string; scanned: number; errors: unknown[] };
type Conflict = { id: string; path: string; code: string };
export function Sync({ auth }: { auth: Auth }) {
  const [result, setResult] = useState<{
      index: IndexState;
      conflicts: Page<Conflict>;
      healthy: boolean;
    }>(),
    [error, setError] = useState(""),
    [refresh, setRefresh] = useState(0),
    [busy, setBusy] = useState(false),
    [offset, change] = useState(0),
    [notice, setNotice] = useState("");
  useEffect(() => {
    let live = true;
    Promise.all([
      api<IndexState>("/v1/index/status"),
      api<Page<Conflict>>(`/v1/conflicts?limit=20&offset=${offset}`),
      api("/ready").then(
        () => true,
        () => false,
      ),
    ])
      .then(([index, conflicts, healthy]) => {
        if (live) {
          setError("");
          setResult({ index, conflicts, healthy });
        }
      })
      .catch((e) => {
        if (live) setError(message(e));
      });
    return () => {
      live = false;
    };
  }, [refresh, offset]);
  async function rebuild() {
    setBusy(true);
    try {
      await api("/v1/index/rebuild", {
        method: "POST",
        headers: { "X-CSRF-Token": auth.csrf_token },
        body: "{}",
      });
      setNotice("Dizinleme sıraya alındı.");
      setRefresh((v) => v + 1);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <h1>Eşitleme ve sistem durumu</h1>
      <p>
        Obsidian dosyaları asıl kaynaktır. Çakışmalar otomatik olarak
        birleştirilmez.
      </p>
      {error && <p role="alert">{error}</p>}
      <div className="capture-actions">
        <button onClick={() => setRefresh((v) => v + 1)}>Durumu yenile</button>
        <button disabled={busy} onClick={() => void rebuild()}>
          Dizini yeniden oluştur
        </button>
      </div>
      <p role="status">{notice}</p>
      {result && (
        <>
          <h2>Sunucu {result.healthy ? "hazır" : "erişilemiyor"}</h2>
          <p>
            Dizin · {statusLabel[result.index.status] ?? result.index.status}
          </p>
          <p>Taranan belge · {result.index.scanned}</p>
          <p>Hata · {result.index.errors.length}</p>
          <h2>Çakışmalar</h2>
          {result.conflicts.items.map((c) => (
            <p key={c.id}>
              {c.path} · {c.code}
            </p>
          ))}
          {!result.conflicts.items.length && <p>Kayıtlı çakışma yok.</p>}
          <Pager
            offset={offset}
            more={result.conflicts.has_more}
            change={change}
          />
        </>
      )}
    </>
  );
}
type Spend = {
  limit_micros: number;
  spent_micros: number;
  reserved_micros: number;
};
type Count = {
  calls: number;
  input_tokens: number | null;
  output_tokens: number | null;
  cached_tokens: number | null;
  estimated_cost_micros: number;
  reserved_cost_micros: number;
};
type Report = {
  models: (Count & { model: string })[];
  tasks: Page<
    Count & { task_id: string | null; transcription_id: string | null }
  >;
  budgets: {
    task_limit_micros: number;
    speech_limit_micros: number;
    daily: Spend;
    monthly: Spend;
  };
  failures: Record<string, number>;
};
function Totals({ item }: { item: Count }) {
  return (
    <>
      <p>
        {item.calls} çağrı · Tahmini maliyet {money(item.estimated_cost_micros)}{" "}
        · Ayrılan {money(item.reserved_cost_micros)}
      </p>
      <p className="muted">
        Girdi {item.input_tokens ?? "—"} · Çıktı {item.output_tokens ?? "—"} ·
        Önbellek {item.cached_tokens ?? "—"} token
      </p>
    </>
  );
}
function Period({ label, period }: { label: string; period: Spend }) {
  return (
    <section className="spending">
      <h3>{label} bütçe</h3>
      <p>
        {money(period.spent_micros)} / {money(period.limit_micros)}
      </p>
      {period.limit_micros > 0 && (
        <meter
          aria-label={label + " harcama"}
          min={0}
          value={period.spent_micros}
          max={period.limit_micros}
        />
      )}
      <p>Ayrılan {money(period.reserved_micros)}</p>
    </section>
  );
}
export function Usage() {
  const [data, setData] = useState<Report>(),
    [error, setError] = useState(""),
    [offset, change] = useState(0);
  useEffect(() => {
    let live = true;
    api<Report>(`/v1/usage?limit=20&offset=${offset}`)
      .then((d) => {
        if (live) {
          setError("");
          setData(d);
        }
      })
      .catch((e) => {
        if (live) setError(message(e));
      });
    return () => {
      live = false;
    };
  }, [offset]);
  return (
    <>
      <h1>AI kullanımı ve bütçe</h1>
      <p className="atlas-intro">
        Maliyetler tahminidir. Bu sınırlar uygulamada geçerlidir. Sağlayıcının
        faturası ve harcama sınırları farklı olabilir. Bildirilmeyen token
        sayıları çizgiyle gösterilir.
      </p>
      {error && <p role="alert">{error}</p>}
      {data && (
        <>
          <div className="diff">
            <Period label="Günlük" period={data.budgets.daily} />
            <Period label="Aylık" period={data.budgets.monthly} />
          </div>
          <p>
            Görev sınırı {money(data.budgets.task_limit_micros)} · Ses sınırı{" "}
            {money(data.budgets.speech_limit_micros)}
          </p>
          <h2>Modeller</h2>
          <ul className="atlas-list">
            {data.models.map((m) => (
              <li key={m.model}>
                <h3>{m.model}</h3>
                <Totals item={m} />
              </li>
            ))}
          </ul>
          <h2>Başarısız ve bekletilen istekler</h2>
          {Object.entries(data.failures).map(([status, n]) => (
            <p key={status}>
              {statusLabel[status] ?? status} · {n}
            </p>
          ))}
          <h2>Görevler</h2>
          <ul className="atlas-list">
            {data.tasks.items.map((t) => (
              <li key={t.task_id ?? t.transcription_id}>
                {t.task_id ? (
                  <Link href={`/tasks/${t.task_id}`}>{t.task_id}</Link>
                ) : (
                  <>Ses kaydı · {t.transcription_id}</>
                )}
                <Totals item={t} />
              </li>
            ))}
          </ul>
          <Pager offset={offset} more={data.tasks.has_more} change={change} />
        </>
      )}
    </>
  );
}
