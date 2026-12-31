"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { api, type Auth } from "@/lib/api";
import { message, statusLabel, type Task } from "@/lib/world";
export function TaskDetail({
  id,
  auth,
  embedded = false,
}: {
  id: string;
  auth: Auth;
  embedded?: boolean;
}) {
  const [task, setTask] = useState<Task | null>(null),
    [error, setError] = useState("");
  useEffect(() => {
    let alive = true;
    async function load() {
      try {
        const t = await api<Task>(`/v1/tasks/${id}`);
        if (alive) {
          setError("");
          setTask(t);
        }
      } catch (e) {
        if (alive) setError(message(e));
      }
    }
    void load();
    return () => {
      alive = false;
    };
  }, [id]);
  useEffect(() => {
    if (
      !task ||
      ![
        "queued",
        "processing",
        "approved",
        "pending",
        "running",
        "generating",
        "publishing",
      ].includes(task.status)
    )
      return;
    let alive = true;
    const timer = setTimeout(() => {
      if (document.visibilityState === "visible")
        void api<Task>(`/v1/tasks/${id}`)
          .then((t) => {
            if (alive) {
              setError("");
              setTask(t);
            }
          })
          .catch((e) => {
            if (alive) {
              setError(message(e));
              setTask({ ...task });
            }
          });
      else if (alive) setTask({ ...task });
    }, 5000);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [id, task]);
  return (
    <>
      {!embedded && <h1>Fikrin yolculuğu</h1>}
      {error && <p role="alert">{error}</p>}
      {task && (
        <>
          <span className="badge" role="status">
            {statusLabel[task.status] ?? task.status}
          </span>
          <p>{task.message}</p>
          {task.image_id && task.status === "completed" && (
            <Link href={`/gallery?id=${task.image_id}`}>Görseli incele</Link>
          )}
          {task.image_id &&
            ["pending", "pending_queue", "queued"].includes(task.status) && (
              <button
                className="secondary"
                onClick={async () => {
                  try {
                    await api(`/v1/images/${id}/cancel`, {
                      method: "POST",
                      headers: { "X-CSRF-Token": auth.csrf_token },
                    });
                    setTask(await api<Task>(`/v1/tasks/${id}`));
                  } catch (e) {
                    setError(message(e));
                  }
                }}
              >
                Üretimi iptal et
              </button>
            )}
          {task.status === "uncertain" && (
            <p role="alert">
              Ücret alınmış olabilir. Otomatik olarak yeniden denenmez. Yeni bir
              üretim istemeden önce kullanımı kontrol edin.
            </p>
          )}
          <h2>Özgün fikir</h2>
          <p className="prose-preserve">{task.original}</p>
          {task.corrected_text && (
            <>
              <h2>Düzenlenmiş metin</h2>
              <p className="prose-preserve">{task.corrected_text}</p>
            </>
          )}
          {task.findings.map((f, i) => (
            <section key={i}>
              <h2>İnceleme bulgusu</h2>
              <p>{f.explanation}</p>
              <blockquote>{f.quote}</blockquote>
            </section>
          ))}
          <h2>Kaynaklar</h2>
          {task.sources.map((s, i) => (
            <p key={i}>
              {s.entity_id ? (
                <Link href={`/entities/${s.entity_id}`}>
                  {s.name ?? s.document}
                </Link>
              ) : (
                s.document
              )}{" "}
              <span>
                {s.document} {s.status && statusLabel[s.status]} {s.revision}
              </span>
            </p>
          ))}
          {task.image_brief && (
            <>
              <h2>Görsel taslağı</h2>
              <p>{task.image_brief.description}</p>
              {!task.image_id && (
                <Link href={`/images?task=${task.task_id}`}>
                  Atölyede hazırla
                </Link>
              )}
            </>
          )}
          {!embedded && task.proposal && (
            <>
              <h2>Önerilen değişiklik</h2>
              <pre>{task.proposal.after}</pre>
              {task.status === "awaiting_approval" && (
                <Link href="/approvals">Onay merkezine git</Link>
              )}
            </>
          )}
          {task.entity_id && (
            <Link href={`/entities/${task.entity_id}`}>Oluşan kaydı aç</Link>
          )}
          {task.image_id &&
            [
              "failed",
              "stale",
              "budget_exhausted",
              "blocked_provider",
              "uncertain",
              "cancelled",
            ].includes(task.status) && (
              <Link href={`/images?task=${task.task_id}`}>
                Atölyede yeni bir istek hazırla
              </Link>
            )}
          {(task.image_id
            ? ["pending", "queued", "pending_queue", "generating", "publishing"]
            : [
                "failed",
                "pending_queue",
                "blocked_provider",
                "budget_exhausted",
              ]
          ).includes(task.status) && (
            <button
              onClick={() =>
                void api<Task>(`/v1/tasks/${id}/resume`, {
                  method: "POST",
                  headers: { "X-CSRF-Token": auth.csrf_token },
                })
                  .then(setTask)
                  .catch((e) => setError(message(e)))
              }
            >
              {task.image_id
                ? ["pending", "queued", "pending_queue"].includes(task.status)
                  ? "Üretim kuyruğunu kontrol et ve gerekirse devam et"
                  : "Kesintiye uğrayan görevi kontrol et"
                : "Yeniden dene"}
            </button>
          )}
        </>
      )}
    </>
  );
}
