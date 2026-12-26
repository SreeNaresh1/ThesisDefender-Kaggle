import type { Metadata } from "next";
import { Inter, DM_Serif_Display, JetBrains_Mono } from "next/font/google";
import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
});

const dmSerif = DM_Serif_Display({
  weight: "400",
  subsets: ["latin"],
  style: ["normal", "italic"],
  variable: "--font-dm-serif",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-jetbrains-mono",
});

const siteUrl = "https://thesis-defender-kaggle.vercel.app";

export const metadata: Metadata = {
  metadataBase: new URL(siteUrl),
  title: "ThesisDefender (Kaggle Edition) — Google ADK Agent by Sree Naresh A",
  description:
    "ThesisDefender Kaggle Edition by Sree Naresh A (SreeNaresh1) is an adversarial multi-agent reasoning pipeline built with Google ADK and Gemini for stress-testing arguments.",
  authors: [{ name: "Sree Naresh A", url: "https://sreenaresh1.github.io/" }],
  creator: "Sree Naresh A",
  alternates: {
    canonical: "/",
  },
  robots: {
    index: true,
    follow: true,
  },
  openGraph: {
    type: "website",
    url: siteUrl,
    siteName: "ThesisDefender (Kaggle Edition)",
    title: "ThesisDefender (Kaggle Edition) — Google ADK Agent by Sree Naresh A",
    description:
      "Google ADK + Gemini edition of ThesisDefender by Sree Naresh A — adversarial multi-agent argument analysis built for the Kaggle Agents Intensive.",
  },
  twitter: {
    card: "summary",
    title: "ThesisDefender (Kaggle Edition) — by Sree Naresh A",
    description:
      "Google ADK + Gemini adversarial multi-agent app by Sree Naresh A.",
  },
};

const jsonLd = {
  "@context": "https://schema.org",
  "@type": "SoftwareApplication",
  name: "ThesisDefender (Kaggle Edition)",
  url: siteUrl,
  applicationCategory: "DeveloperApplication",
  operatingSystem: "Web",
  description:
    "Google ADK and Gemini edition of ThesisDefender — an adversarial multi-agent reasoning pipeline built for the Kaggle Agents Intensive.",
  sameAs: "https://github.com/SreeNaresh1/ThesisDefender-Kaggle",
  author: {
    "@type": "Person",
    "@id": "https://sreenaresh1.github.io/#person",
    name: "Sree Naresh A",
    alternateName: "SreeNaresh1",
    url: "https://sreenaresh1.github.io/",
    sameAs: [
      "https://github.com/SreeNaresh1",
      "https://www.linkedin.com/in/sreenaresh1/",
    ],
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className={`${inter.variable} ${dmSerif.variable} ${jetbrainsMono.variable} font-sans`}>
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}
        />
        {children}
      </body>
    </html>
  );
}
