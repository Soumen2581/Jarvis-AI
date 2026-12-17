import type { Metadata } from "next";
import { IBM_Plex_Mono, Inter, Space_Grotesk } from "next/font/google";
import "./globals.css";
import { JarvisStreamProvider } from "@/lib/use-jarvis-stream";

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
  title: "J.A.R.V.I.S. · DevOS",
  description: "Local-first personal AI operating system powered by DevOS, OpenJarvis, and Ollama",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${inter.variable} ${spaceGrotesk.variable} ${ibmMono.variable} dark h-full scroll-smooth antialiased`}
    >
      <body className="min-h-full bg-[#05070B] text-[#EAF6FF] selection:bg-[#53DFFF]/25 selection:text-[#EAF6FF]">
        <JarvisStreamProvider>{children}</JarvisStreamProvider>
      </body>
    </html>
  );
}
