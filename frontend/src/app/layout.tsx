import type { Metadata } from "next";
import "./globals.css";
import "./phase2.css";
import "./studio.css";
import "./recording.css";
import "./listening.css";
import "./poster.css";

export const metadata: Metadata = {
  title: "声律工坊 · 把故事唱成自己的歌",
  description: "为民谣驻唱与爱好者准备的词曲创作、录唱与发行工作台。",
};

export default function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="zh-CN"><body><a href="#main-content" className="sr-only focus:not-sr-only">跳到主要内容</a>{children}</body></html>;
}
