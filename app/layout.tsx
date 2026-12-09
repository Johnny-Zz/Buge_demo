import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import { Analytics } from "@vercel/analytics/next";
import { Toaster } from "@/components/ui/toaster";
import "./globals.css";

const geist = Geist({ subsets: ["latin"] });
const geistMono = Geist_Mono({
  subsets: ["latin"],
  variable: "--font-geist-mono",
});

export const metadata: Metadata = {
  title: "不鸽 Buge · 个人工作台",
  description: "把重要的事，放进真实的时间里。个人任务与时间规划工具。",
  icons: {
    icon: [
      { url: "/icon.svg?v=buge-2", type: "image/svg+xml" },
      {
        url: "/icon-light-32x32.png?v=buge-2",
        type: "image/png",
        sizes: "32x32",
      },
    ],
    apple: "/apple-icon.png?v=buge-2",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN" className="dark">
      <body
        className={`${geist.className} ${geistMono.variable} font-sans antialiased bg-background`}
      >
        {children}
        <Toaster />
        {process.env.NODE_ENV === "production" &&
          process.env.VERCEL === "1" && <Analytics />}
      </body>
    </html>
  );
}
