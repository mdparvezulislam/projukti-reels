import type { Metadata } from "next";
import { Suspense } from "react";
import { JetBrains_Mono, Noto_Sans_Bengali, Plus_Jakarta_Sans } from "next/font/google";
import "./globals.css";
import { StudioShell } from "@/components/studio-shell";

const plusJakarta = Plus_Jakarta_Sans({
  variable: "--font-sans-ui",
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
});

const notoBengali = Noto_Sans_Bengali({
  variable: "--font-bengali-ui",
  subsets: ["bengali"],
  weight: ["400", "600", "700"],
});

const jetbrainsMono = JetBrains_Mono({
  variable: "--font-mono-ui",
  subsets: ["latin"],
  weight: ["400", "500", "600"],
});

export const metadata: Metadata = {
  title: "Projukti Reels — Broadcast Automation Studio",
  description: "Automated Bangla & English tech reel pipeline for Mac Mini M1",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      suppressHydrationWarning
      className={`${plusJakarta.variable} ${notoBengali.variable} ${jetbrainsMono.variable}`}
    >
      <head>
        <meta name="color-scheme" content="light" />
        <script
          dangerouslySetInnerHTML={{
            __html:
              "try{var t=localStorage.getItem('projukti-theme');if(t==='dark'){document.documentElement.classList.add('dark');var m=document.querySelector('meta[name=\"color-scheme\"]');if(m)m.content='dark';}}catch(e){}",
          }}
        />
      </head>
      <body className="min-h-dvh bg-background text-foreground">
        <Suspense fallback={<div className="min-h-dvh bg-background" />}>
          <StudioShell>{children}</StudioShell>
        </Suspense>
      </body>
    </html>
  );
}
