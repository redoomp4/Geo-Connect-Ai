import type { Metadata } from "next";
import { Host_Grotesk } from "next/font/google";
import "./globals.css";

const hostGrotesk = Host_Grotesk({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  display: "swap",
  variable: "--font-host-grotesk",
});

export const metadata: Metadata = {
  title: "GeoConnect-AI | Otomatisasi Topologi JTR-Gardu & Lisensi 1 Perangkat untuk QGIS",
  description:
    "Plugin QGIS berbasis graf topologi Union-Find, R-Tree, dan MST adaptif untuk merapikan sambungan JTR ke Gardu, kawasan gardu, dan jalur SLTR secara otomatis.",
  icons: {
    icon: "/assets/icon.png",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="id" className={hostGrotesk.variable}>
      <body>{children}</body>
    </html>
  );
}
