import type { Metadata } from "next";
import localFont from "next/font/local";
import "./globals.css";

// Pretendard (SIL OFL 1.1) — 한국어 KS X 1001 서브셋, 4굵기
const pretendard = localFont({
  src: [
    { path: "./fonts/Pretendard-Regular.subset.woff2", weight: "400", style: "normal" },
    { path: "./fonts/Pretendard-Medium.subset.woff2", weight: "500", style: "normal" },
    { path: "./fonts/Pretendard-SemiBold.subset.woff2", weight: "600", style: "normal" },
    { path: "./fonts/Pretendard-Bold.subset.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-pretendard",
  display: "swap",
});

// 크레용 손글씨. 달력의 월·남은 날 같은 짧은 장식에만 써요. 필요한 글자만 담은 작은 파일이에요 (SIL OFL 1.1).
const crayon = localFont({ src: "./fonts/Gaegu-Bold.crayon.woff2", weight: "700", variable: "--font-crayon", display: "swap" });

export const metadata: Metadata = {
  title: "떼돈",
  description: "미리 낸 이용권, 남은 권리까지 챙겨요.",
  manifest: "/manifest.webmanifest",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ko" className={`${pretendard.variable} ${crayon.variable} h-full antialiased`}>
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
