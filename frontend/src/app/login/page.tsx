"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { api, type Auth } from "@/lib/api";
import { Brand } from "@/components/brand";
export default function Login() {
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError("");
    const data = new FormData(event.currentTarget);
    try {
      await api<Auth>("/auth/login", { method: "POST", body: JSON.stringify({ email: data.get("email"), password: data.get("password") }) });
      localStorage.setItem("session-change",crypto.randomUUID());
      router.replace("/dashboard");
    } catch (e) { setError(e instanceof Error ? e.message : "Oturum açılamadı."); }
    finally { setBusy(false); }
  }
  return <div className="login-shell"><aside className="story"><Brand />
    <div className="story-copy"><div className="star-map" aria-hidden="true"><span /><span /><span /></div>
    <h1>Her dünyanın<br />bir başlangıcı var.</h1><p>Fikirlerinize yer açın.<br />Hikâyeniz size ait kalsın.</p></div>
    <p className="story-foot">Size ait bir evren. Size özel bir alan.</p></aside>
    <main id="main" className="login-main"><div className="login-form"><p className="muted mb-3">Fantasy OS’e hoş geldiniz</p>
    <h2>Çalışma alanınıza girin</h2><p className="muted mt-3 mb-8">Devam etmek için hesabınızla oturum açın.</p>
    <form onSubmit={submit} aria-busy={busy}>
      <label htmlFor="email">E-posta adresi</label><input id="email" name="email" type="email" autoComplete="username" required maxLength={254} placeholder="adiniz@ornek.com" />
      <label htmlFor="password">Parola</label><input id="password" name="password" type="password" autoComplete="current-password" required maxLength={128} />
      {error && <p className="error" role="alert">{error}</p>}
      <button className="primary w-full" disabled={busy} type="submit">{busy ? "Oturum açılıyor…" : "Oturum aç"}</button>
    </form><p className="help">Bu çalışma alanı özeldir. Hesap erişimi için yöneticinizle iletişime geçin.</p>
    </div><footer>Hayal gücünüze ayrılmış bir yer.</footer></main></div>;
}
