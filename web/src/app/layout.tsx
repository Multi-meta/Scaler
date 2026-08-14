import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "PII Redaction Tool",
  description: "Upload a .docx file and get PII replaced with realistic fake data — names, emails, phones, SSNs, and more.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
      style={{ colorScheme: "light" }}
    >
      <body
        className="min-h-full flex flex-col"
        style={{ background: "linear-gradient(135deg, #f1f5f9 0%, #e0e7ff 100%)", minHeight: "100vh" }}
      >
        {children}
      </body>
    </html>
  );
}
