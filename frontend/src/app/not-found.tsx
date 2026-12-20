import Link from "next/link";
import { JhalakPage } from "@/components/jhalak-ui";

export default function NotFound() {
  return (
    <JhalakPage>
      <main className="panel">
        <span className="eyebrow">404</span>
        <h2>This page doesn’t exist.</h2>
        <div className="row"><Link href="/" className="btn primary">Go home</Link></div>
      </main>
    </JhalakPage>
  );
}
