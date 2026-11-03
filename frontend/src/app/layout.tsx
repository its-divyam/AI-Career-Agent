import "./globals.css";
import type { Metadata } from "next";
import Nav from "@/components/Nav";
import { ToastProvider } from "@/components/ui/Toast";

export const metadata: Metadata = {
  title: "Skillgraph",
  description: "Analyze your skills, find gaps, and match to the right careers.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-gray-50 text-gray-900">
        <a
          href="#main"
          className="sr-only rounded-lg bg-indigo-900 px-4 py-2 text-white focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50"
        >
          Skip to content
        </a>
        <ToastProvider>
          <Nav />
          <main id="main" className="mx-auto max-w-7xl px-4 py-8">
            {children}
          </main>
        </ToastProvider>
      </body>
    </html>
  );
}
