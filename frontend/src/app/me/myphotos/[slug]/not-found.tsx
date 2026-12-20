import Link from "next/link";
import { JhalakPage } from "@/components/jhalak-ui";
import { SiteIcon } from "@/components/site-icon";
import { getSiteUser } from "@/lib/site-user";
import "./event-gallery.css";

export default async function EventNotFound() {
  const user = await getSiteUser();
  return (
    <JhalakPage user={user}>
      <main className="guest-gallery panel gallery-panel">
        <h1 className="gallery-state-title">Event not found</h1>
        <p className="muted">Check the link with your organizer.</p>
        <div className="row"><Link className="btn gallery-button" href="/me/myphotos"><SiteIcon name="back" /> My photos</Link></div>
      </main>
    </JhalakPage>
  );
}
