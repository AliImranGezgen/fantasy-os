import type { MetadataRoute } from "next";
export default function manifest(): MetadataRoute.Manifest {
  return { name: "Fantasy OS", short_name: "Fantasy OS", description: "Özel dünya kurma çalışma alanınız.",
    lang: "tr", start_url: "/dashboard", scope: "/", display: "standalone", background_color: "#f4f6f8",
    theme_color: "#142739", icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icon-maskable.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ] };
}
