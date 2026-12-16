import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Paytm Kavach — Demo Payment Review",
  description:
    "AI-powered financial trust assistant prototype for comparing payment messages and screenshots before paying.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full font-sans text-slate-900">{children}</body>
    </html>
  );
}
