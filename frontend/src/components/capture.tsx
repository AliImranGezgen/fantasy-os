"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Voice } from "./voice";
import { type Auth } from "@/lib/api";
import {
  listQueue,
  readLocal,
  writeDraft,
  enqueueIdea,
  type QueueItem,
} from "@/lib/local-vault";
import { message, statusLabel } from "@/lib/world";
export function Capture({ auth }: { auth: Auth }) {
  const [text, setText] = useState(""),
    [ready, setReady] = useState(false),
    [error, setError] = useState(""),
    [items, setItems] = useState<QueueItem[]>([]);
  const running = useRef(false);
  useEffect(() => {
    let alive = true;
    Promise.all([
      readLocal<string>(auth.user.id, "draft", "current"),
      listQueue(auth.user.id),
    ])
      .then(([draft, queue]) => {
        if (alive) {
          setText(draft ?? "");
          setItems(queue);
          setReady(true);
        }
      })
      .catch((e) => setError(message(e)));
    return () => {
      alive = false;
    };
  }, [auth.user.id]);

  const [saved, setSaved] = useState(false),
    [busy, setBusy] = useState(false);
  const version = useRef(0);
  function edit(value: string) {
    const revision = ++version.current;
    setText(value);
    setSaved(false);
    void writeDraft(auth.user.id, value)
      .then(() => {
        if (revision === version.current) setSaved(true);
      })
      .catch((e) => setError(message(e)));
  }
  useEffect(() => {
    function refresh() {
      void listQueue(auth.user.id)
        .then(setItems)
        .catch((e) => setError(message(e)));
    }
    window.addEventListener("outbox-change", refresh);
    return () => window.removeEventListener("outbox-change", refresh);
  }, [auth.user.id]);
  async function submit() {
    if (!text.trim() || running.current) return;
    running.current = true;
    setBusy(true);
    try {
      const id = crypto.randomUUID();
      await enqueueIdea(auth.user.id, {
        id,
        body: { idempotency_key: id, text },
        created_at: new Date().toISOString(),
        status: "pending",
      });
      version.current++;
      setSaved(false);
      setText("");
      setItems(await listQueue(auth.user.id));
      setError("");
    } catch (e) {
      setError(message(e));
    } finally {
      running.current = false;
      setBusy(false);
    }
  }
  return (
    <>
      <h1>Fikir defteri</h1>
      <p className="atlas-intro">
        Henüz adı konmamış bir yer, bir karakter, bir cümle. Dünyanız burada
        büyür.
      </p>
      <section className="writing-desk">
        <label htmlFor="idea">Aklınızdaki fikri yazın</label>
        <textarea
          id="idea"
          value={text}
          maxLength={12000}
          disabled={busy || !ready}
          onChange={(e) => edit(e.target.value)}
          placeholder="Fikrinizin dilini ve hayalî isimlerini koruyun…"
        />
        <div className="capture-actions">
          <span>{text.length} / 12.000</span>
          <button
            disabled={busy || !ready || !text.trim()}
            onClick={() => void submit()}
          >
            Fikri gönder
          </button>
        </div>
        <span role="status">{saved ? "Taslak kaydedildi" : ""}</span>
        {ready && (
          <Voice
            auth={auth}
            disabled={busy}
            append={(value) => edit([text, value].filter(Boolean).join("\n"))}
            remaining={12000 - text.length - (text ? 1 : 0)}
          />
        )}
        <p className="muted">
          Taslak bu cihazda saklanır. Gönderimler uygulama açıkken bağlantı
          geldiğinde yeniden denenir.
        </p>
        {error && <p role="alert">{error}</p>}
      </section>
      <h2>Cihazdaki gönderimler</h2>
      {items.length === 0 ? (
        <p>Henüz gönderim yok. İlk fikrinizi yukarıya yazın.</p>
      ) : (
        <ul className="atlas-list">
          {items.map((item) => (
            <li key={item.id}>
              <p>{item.body.text}</p>
              <span className="badge">{statusLabel[item.status]}</span>
              {item.error && <p role="alert">{item.error}</p>}
              {item.task_id && (
                <Link href={`/tasks/${item.task_id}`}>İşlem sonucunu aç</Link>
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
