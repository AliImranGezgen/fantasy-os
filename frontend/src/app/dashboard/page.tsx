"use client";
import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api, ApiError, type Auth } from "@/lib/api";
import { Brand } from "@/components/brand";
export default function Dashboard() {
  const router = useRouter();
  const [auth, setAuth] = useState<Auth | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api<Auth>("/auth/me")
    .then(next => { setAuth(next); setError(""); })
    .catch((e: unknown) => {
      if (e instanceof ApiError && e.status === 401) { setAuth(null); router.replace("/login"); }
      else setError(e instanceof Error ? e.message : "Bilgiler yüklenemedi.");
    }), [router]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    const refresh = () => { if (document.visibilityState === "visible") void load(); };
    document.addEventListener("visibilitychange", refresh);
    return () => document.removeEventListener("visibilitychange", refresh);
  }, [load]);
  async function logout() {
    if (!auth) return;
    setBusy(true); setError("");
    try { await api<void>("/auth/logout", { method: "POST", headers: { "X-CSRF-Token": auth.csrf_token } });
      setAuth(null); window.location.replace("/login");
    } catch (e) { if (e instanceof ApiError && e.status === 401) { setAuth(null); window.location.replace("/login"); }
      else setError(e instanceof Error ? e.message : "Oturum kapatılamadı."); }
    finally { setBusy(false); }
  }
  return <div className="workspace"><header className="topbar"><Brand /><div className="account">
    {auth && <><span>{auth.user.display_name}</span><button className="secondary" onClick={logout} disabled={busy}>{busy ? "Kapatılıyor…" : "Oturumu kapat"}</button></>}</div></header>
    <main id="main" className="dashboard">
      {error && <div className="error" role="alert">{error} <button className="text-button" onClick={() => void load()}>Tekrar dene</button></div>}
      {!auth ? <p role="status">{error ? "Çalışma alanı yüklenemedi." : "Çalışma alanı yükleniyor…"}</p> : <>
      <div className="welcome"><p className="muted mb-3">Çalışma alanınız</p><h1>Hoş geldiniz, {auth.user.display_name}.</h1>
      <p className="muted mt-4">Bir sonraki hikâyeniz için sakin bir başlangıç.</p></div>
      <section className="empty-state" aria-labelledby="empty-title"><div className="compass" aria-hidden="true">✧</div>
      <h2 id="empty-title">Dünyanız için yer hazır.</h2><p>Henüz bir dünya yok. Dünya oluşturma ve hikâye düzenleme özellikleri sonraki aşamada eklenecek.</p>
      <span className="phase-note">Şimdilik hesabınızla güvenli biçimde oturum açabilirsiniz.</span></section>
      <section className="account-panel" aria-labelledby="account-title"><div><h2 id="account-title">Hesabınız</h2><p className="muted">Bu oturumda kullanılan hesap bilgileri.</p></div>
      <dl><div><dt>Ad</dt><dd>{auth.user.display_name}</dd></div><div><dt>E-posta</dt><dd>{auth.user.email}</dd></div></dl></section></>}
    </main><footer className="dashboard-footer">Fantasy OS <span>Özel çalışma alanı</span></footer></div>;
}
