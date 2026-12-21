import MelodyPage from "./melody/page";
import { InspirationGrid } from "@/components/inspiration/InspirationGrid";

export default function Home() {
  if (process.env.MELODY_REVIEW_ONLY === "true") return <MelodyPage />;
  return <main id="main-content" className="listening-room"><InspirationGrid /></main>;
}
