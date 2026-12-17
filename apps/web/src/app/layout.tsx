import type { Metadata } from "next";
import { IBM_Plex_Mono, Instrument_Sans } from "next/font/google";
import "./globals.css";
import { JarvisStreamProvider } from "@/lib/use-jarvis-stream";

const instrumentSans = Instrument_Sans({
  variable: "--font-instrument-sans",
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
});

const ibmMono = IBM_Plex_Mono({
  variable: "--font-ibm-plex-mono",
  subsets: ["latin"],
  weight: ["400", "500"],
});

export const metadata: Metadata = {
  title: "DevOS · JARVIS",
  description: "Local-first personal AI assistant & developer operating environment",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${instrumentSans.variable} ${ibmMono.variable} dark h-full antialiased`}
    >
      <body className="min-h-full bg-[#050810] text-slate-200 selection:bg-sky-500/30 selection:text-sky-100">
        <JarvisStreamProvider>{children}</JarvisStreamProvider>
      </body>
    </html>
  );
}
