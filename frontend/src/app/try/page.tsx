import { MelodyDesk } from "@/components/inspiration/MelodyDesk";

export const metadata = { title: "声律工坊 · 写一首自己的歌", robots: { index: false, follow: false } };

export default function GuestPage() {
  return <main id="main-content" className="listening-room"><MelodyDesk trial /></main>;
}
