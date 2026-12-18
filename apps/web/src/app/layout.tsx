import type { Metadata } from "next";
import { IBM_Plex_Mono, Inter, Space_Grotesk } from "next/font/google";
import "./globals.css";
import { JarvisStreamProvider } from "@/lib/use-jarvis-stream";
import { WakeWordProvider } from "@/lib/use-wake-word";

const inter = Inter({
  variable: "--font-inter",
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
});

const spaceGrotesk = Space_Grotesk({
  variable: "--font-space-grotesk",
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
});

const ibmMono = IBM_Plex_Mono({
  variable: "--font-ibm-plex-mono",
  subsets: ["latin"],
  weight: ["400", "500"],
});

export const metadata: Metadata = {
  metadataBase: new URL(process.env.NEXT_PUBLIC_SITE_URL ?? "http://127.0.0.1:3100"),
  title: "J.A.R.V.I.S. · DevOS",
  description: "Local-first personal intelligence system powered by DevOS, Hermes Agent, and Ollama",
  icons: {
    icon: [
      { url: "/favicon.ico", sizes: "any" },
      { url: "/icon.png", type: "image/png", sizes: "512x512" },
    ],
    apple: [{ url: "/apple-icon.png", sizes: "180x180", type: "image/png" }],
  },
  openGraph: {
    title: "J.A.R.V.I.S. · Personal Intelligence System",
    description: "Local-first personal intelligence system powered by DevOS, Hermes Agent, and Ollama",
    images: [{ url: "/brand/jarvis-lockup.png", width: 399, height: 358, alt: "J.A.R.V.I.S. Logo" }],
  },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${inter.variable} ${spaceGrotesk.variable} ${ibmMono.variable} dark h-full scroll-smooth antialiased`}
    >
      <body className="min-h-full bg-[#05070B] text-[#EAF6FF] selection:bg-[#53DFFF]/25 selection:text-[#EAF6FF]">
        <JarvisStreamProvider>
          <WakeWordProvider>{children}</WakeWordProvider>
        </JarvisStreamProvider>
      </body>
    </html>
  );
}
