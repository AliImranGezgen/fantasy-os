import type { Metadata, Viewport } from "next";
import "./globals.css";
import { Pwa } from "@/components/pwa";
export const metadata: Metadata = { title: { default: "Fantasy OS", template: "%s | Fantasy OS" },
  description: "Dünyalarınız için özel çalışma alanı.", manifest: "/manifest.webmanifest",
  appleWebApp: { capable: true, title: "Fantasy OS", statusBarStyle: "default" } };
export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#142739" };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="tr"><body><a href="#main" className="skip">İçeriğe geç</a>{children}<Pwa /></body></html>;
}
