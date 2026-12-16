import type { Metadata, Viewport } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Paytm Kavach — Check before you pay",
  description:
    "A demonstration of AI-assisted payment protection: compare a payment request with the payment you are about to make. Synthetic data only.",
};

export const viewport: Viewport = {
  themeColor: "#071D3B",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
