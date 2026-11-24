import type { Metadata, Viewport } from "next";
import { Fraunces, Geist_Mono, Instrument_Sans } from "next/font/google";
import { Providers } from "@/components/providers";
import "./globals.css";

// Instrument Sans for reading, Fraunces (a soft old-style serif) for headings and the wordmark, Geist Mono for numbers.
const bodySans = Instrument_Sans({ variable: "--font-body", subsets: ["latin"] });
const display = Fraunces({ variable: "--font-display", subsets: ["latin"], axes: ["opsz"], style: ["normal", "italic"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Sift",
  description: "Search eBay, OfferUp and Facebook Marketplace at once, with a scam check on every listing.",
};
export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: dark)", color: "#16181b" },
    { media: "(prefers-color-scheme: light)", color: "#f3f4f1" },
  ],
};

// Dark is the default; a saved choice is applied before first paint so the theme never flashes.
const themeScript = `try{if(localStorage.getItem("sift-theme")==="light")document.documentElement.classList.remove("dark")}catch(e){}`;

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`dark ${bodySans.variable} ${display.variable} ${geistMono.variable}`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body className="min-h-dvh">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
