"use client";
import { useEffect, useRef, useState } from "react";
import { api, type Auth } from "@/lib/api";
import { readAudio, saveAudio, removeLocal } from "@/lib/local-vault";
import { message, statusLabel, type Transcription } from "@/lib/world";

async function wav(blob: Blob) {
  const context = new AudioContext({ sampleRate: 16000 });
  try {
    const decoded = await context.decodeAudioData(await blob.arrayBuffer());
    const frames = Math.min(90 * 16000, Math.round(decoded.duration * 16000));
    const offline = new OfflineAudioContext(1, frames, 16000);
    const source = offline.createBufferSource();
    source.buffer = decoded;
    source.connect(offline.destination);
    source.start();
    const samples = (await offline.startRendering()).getChannelData(0);
    const data = new DataView(new ArrayBuffer(44 + frames * 2));
    function label(offset: number, s: string) {
      for (let i = 0; i < s.length; i++)
        data.setUint8(offset + i, s.charCodeAt(i));
    }
    label(0, "RIFF");
    data.setUint32(4, 36 + 2 * frames, true);
    label(8, "WAVEfmt ");
    data.setUint32(16, 16, true);
    data.setUint16(20, 1, true);
    data.setUint16(22, 1, true);
    data.setUint32(24, 16000, true);
    data.setUint32(28, 32000, true);
    data.setUint16(32, 2, true);
    data.setUint16(34, 16, true);
    label(36, "data");
    data.setUint32(40, frames * 2, true);
    samples.forEach((v, i) =>
      data.setInt16(44 + i * 2, Math.min(1, Math.max(-1, v)) * 32767, true),
    );
    return new Blob([data], { type: "audio/wav" });
  } finally {
    await context.close();
  }
}
type Clip = { id: string; blob: Blob };
export function Voice({
  auth,
  append,
  remaining,
  disabled,
}: {
  auth: Auth;
  append: (value: string) => void;
  remaining: number;
  disabled: boolean;
}) {
  const [clip, setClip] = useState<Clip | null>(null),
    [job, setJob] = useState<Transcription | null>(null);
  const [text, setText] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(true),
    [recording, setRecording] = useState(false);
  const recorder = useRef<MediaRecorder | null>(null),
    alive = useRef(false);
  const owner = auth.user.id;
  useEffect(() => {
    alive.current = true;
    void readAudio(owner)
      .then(setClip)
      .catch((e) => setError(message(e)))
      .finally(() => setBusy(false));
    return () => {
      alive.current = false;
      const r = recorder.current;
      if (r?.state === "recording") r.stop();
      r?.stream.getTracks().forEach((t) => t.stop());
    };
  }, [owner]);
  async function start() {
    setBusy(true);
    setError("");
    let stream: MediaStream | undefined;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!alive.current) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      const r = new MediaRecorder(stream, { audioBitsPerSecond: 96000 });
      const chunks: Blob[] = [];
      recorder.current = r;
      r.ondataavailable = (e) => chunks.push(e.data);
      const timer = setTimeout(() => {
        if (r.state === "recording") r.stop();
      }, 89500);
      r.onstop = async () => {
        clearTimeout(timer);
        r.stream.getTracks().forEach((t) => t.stop());
        setRecording(false);
        setBusy(true);
        try {
          const blob = await wav(new Blob(chunks, { type: r.mimeType }));
          const id = crypto.randomUUID();
          setClip({ id, blob });
          await saveAudio(owner, blob, id);
        } catch {
          setError(
            "Ses dönüştürülemedi veya cihazda saklanamadı. Tarayıcı desteğini ve boş alanı kontrol edin.",
          );
        } finally {
          setBusy(false);
        }
      };
      r.start();
      setRecording(true);
    } catch {
      stream?.getTracks().forEach((t) => t.stop());
      setError(
        "Mikrofon açılamadı. İzinleri ve tarayıcı desteğini kontrol edin.",
      );
    } finally {
      setBusy(false);
    }
  }
  const active = job && ["queued", "processing"].includes(job.status);
  useEffect(() => {
    if (!job || !active || busy) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      void api<Transcription>("/v1/transcriptions/" + job.id, {
        signal: controller.signal,
      })
        .then((next) => {
          if (!controller.signal.aborted) {
            setJob(next);
            setText(next.transcript ?? "");
          }
        })
        .catch((e) => {
          if (!controller.signal.aborted) setError(message(e));
        });
    }, 2000);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [job, active, busy]);
  async function request(action: "cancel" | "resume" | "upload" | "refresh") {
    if (!clip) return;
    setBusy(true);
    setError("");
    try {
      const headers = { "X-CSRF-Token": auth.csrf_token };
      const next = await api<Transcription>(
        "/v1/transcriptions" +
          (action === "upload"
            ? ""
            : "/" + job?.id + (action === "refresh" ? "" : "/" + action)),
        action === "refresh"
          ? {}
          : action === "upload"
            ? {
                method: "POST",
                headers: {
                  ...headers,
                  "Content-Type": "audio/wav",
                  "Idempotency-Key": clip.id,
                },
                body: clip.blob,
              }
            : { method: "POST", headers },
      );
      setJob(next);
      setText(next.transcript ?? "");
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  async function clear() {
    try {
      await removeLocal(owner, "audio", "current");
      setClip(null);
      setJob(null);
      setText("");
      setError("");
    } catch (e) {
      setError(message(e));
    }
  }
  return (
    <section aria-label="Sesli fikir">
      <div className="capture-actions">
        {!clip &&
          (recording ? (
            <button onClick={() => recorder.current?.stop()}>
              Kaydı durdur
            </button>
          ) : (
            <button disabled={busy} onClick={start}>
              Kaydı başlat
            </button>
          ))}
        <span>{recording ? "Kayıt sürüyor · " : ""}En fazla 90 saniye</span>
        {clip && !job && (
          <button
            disabled={busy || !auth.csrf_token}
            onClick={() => request("upload")}
          >
            Yazıya çevir
          </button>
        )}
        {job && (
          <span role="status">
            {statusLabel[job.status]} {job.message}
          </span>
        )}
        {job && active && (
          <button disabled={busy} onClick={() => request("refresh")}>
            Durumu kontrol et
          </button>
        )}
        {job &&
          !active &&
          !["cancelled", "expired", "completed"].includes(job.status) && (
            <button disabled={busy} onClick={() => request("resume")}>
              Yeniden dene
            </button>
          )}
        {job && !["cancelled", "expired", "completed"].includes(job.status) ? (
          <button disabled={busy} onClick={() => request("cancel")}>
            İşlemi iptal et
          </button>
        ) : (
          clip && (
            <button disabled={busy} onClick={clear}>
              Cihazdaki kaydı sil
            </button>
          )
        )}
      </div>
      {clip && !job && (
        <p>Yazıya çevirmek için ses kaydı harici sağlayıcıya gönderilir.</p>
      )}
      {job?.transcript && (
        <>
          <label>
            Döküm
            <textarea value={text} onChange={(e) => setText(e.target.value)} />
          </label>
          {text.length > remaining && (
            <p>Metne eklemek için dökümü kısaltın.</p>
          )}
          <button
            disabled={disabled || !text.trim() || text.length > remaining}
            onClick={() => append(text)}
          >
            Metne ekle
          </button>
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
