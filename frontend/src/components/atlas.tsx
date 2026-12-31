"use client";
import { usePathname } from "next/navigation";
import Link from "next/link";
import { useEffect, useState } from "react";
import { retryWhileActive } from "@/lib/outbox";
import { ApiError, api, type Auth } from "@/lib/api";
import { Brand } from "./brand";
const sections = [
  ["dashboard", "Fikir defteri"],
  ["ideas", "Fikir geçmişi"],
  ["approvals", "Onay merkezi"],
  ["images", "Görsel Atölyesi"],
  ["gallery", "Görsel Galerisi"],
  ["encyclopedia", "Ansiklopedi"],
  ["search", "Arama"],
  ["graph", "İlişki atlası"],
  ["timeline", "Zaman çizelgesi"],
  ["usage", "Kullanım"],
  ["settings", "Ayarlar"],
  ["sync", "Eşitleme"],
];
export function Atlas({
  children,
}: {
  children: (auth: Auth) => React.ReactNode;
}) {
  const pathname = usePathname();
  const [auth, setAuth] = useState<Auth | null>(null),
    [error, setError] = useState("");
  const [offline, setOffline] = useState(false);
  useEffect(() => {
    let active = true;
    function clear() {
      sessionStorage.removeItem("author");
      location.replace("/login");
    }
    async function identify() {
      try {
        const current = await api<Auth>("/auth/me");
        if (!active) return;
        sessionStorage.setItem("author", current.user.id);
        setAuth(current);
        setOffline(false);
        setError("");
      } catch (e) {
        if (!active) return;
        if (e instanceof ApiError && e.status === 401) {
          clear();
          return;
        }
        const id = sessionStorage.getItem("author");
        if (!navigator.onLine && location.pathname === "/dashboard") {
          setOffline(true);
          if (id)
            setAuth({
              user: { id, email: "", display_name: "" },
              csrf_token: "",
            });
        } else setError("Oturum doğrulanamadı. Bağlantınızı kontrol edin.");
      }
    }
    function changed(e: StorageEvent) {
      if (e.key === "session-change") clear();
    }
    window.addEventListener("storage", changed);
    function disconnect() {
      setOffline(true);
    }
    window.addEventListener("offline", disconnect);
    window.addEventListener("online", identify);
    void identify();
    return () => {
      active = false;
      window.removeEventListener("offline", disconnect);
      window.removeEventListener("online", identify);
      window.removeEventListener("storage", changed);
    };
  }, []);
  const owner = auth?.user.id;
  useEffect(() => (owner ? retryWhileActive(owner) : undefined), [owner]);
  async function logout() {
    if (!auth) return;
    try {
      await api("/auth/logout", {
        method: "POST",
        headers: { "X-CSRF-Token": auth.csrf_token },
      });
      sessionStorage.removeItem("author");
      localStorage.setItem("session-change", crypto.randomUUID());
      setAuth(null);
      location.replace("/login");
    } catch {
      setError("Oturum kapatılamadı. Yeniden deneyin.");
    }
  }
  return (
    <div className="atlas">
      <aside className="atlas-nav">
        <Brand />
        <nav aria-label="Atlas bölümleri">
          {sections.map(([path, label]) => (
            <Link
              aria-current={pathname === "/" + path ? "page" : undefined}
              prefetch={false}
              key={path}
              href={`/${path}`}
            >
              {label}
            </Link>
          ))}
        </nav>
      </aside>
      <div className="atlas-content">
        <header className="atlas-top">
          <span>Özel dünya atlasınız</span>
          {offline && <strong role="status">Çevrimdışı</strong>}
          {auth && !offline && <button onClick={logout}>Oturumu kapat</button>}
        </header>
        <main id="main">
          {error && (
            <p role="alert">
              {error} <Link href="/login">Giriş yap</Link>
            </p>
          )}
          {auth ? (
            <div key={auth.user.id}>{children(auth)}</div>
          ) : offline ? (
            <h1>Şu anda çevrimdışısınız.</h1>
          ) : (
            <p role="status">Çalışma alanı yükleniyor…</p>
          )}
        </main>
      </div>
    </div>
  );
}
