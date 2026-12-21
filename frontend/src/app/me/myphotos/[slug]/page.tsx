import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { JhalakPage } from "@/components/jhalak-ui";
import EventGallery from "@/components/event-gallery";
import PublicEventGallery from "@/components/public-event-gallery";
import { SiteIcon } from "@/components/site-icon";
import type { GuestEventDetails } from "@/components/event-photo-search";
import { guestEventPath, validEventSlug } from "@/lib/guest-event-path";
import { getSiteUser } from "@/lib/site-user";
import "./event-gallery.css";

export const metadata: Metadata = { title: "Event photos" };

async function getEvent(slug: string) {
  const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api";
  try {
    const response = await fetch(apiUrl + "/public/events/" + encodeURIComponent(slug), { cache: "no-store" });
    if (response.status === 404) return { status: "missing" } as const;
    if (response.ok) return { status: "found", event: await response.json() as GuestEventDetails } as const;
  } catch {}
  return { status: "unavailable" } as const;
}

export default async function GuestEventPage({ params }: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  if (!validEventSlug(slug)) notFound();
  const target = guestEventPath(slug);
  const [user, result] = await Promise.all([getSiteUser(), getEvent(slug)]);
  if (result.status === "missing") notFound();

  if (result.status === "unavailable") {
    return (
      <JhalakPage user={user} target={target} publicEvent>
        <main className="guest-gallery panel gallery-panel">
          <h1 className="gallery-state-title">Event unavailable</h1>
          <p className="muted">Couldn’t open this event. Try again in a moment.</p>
          {user && <div className="row"><Link className="btn gallery-button" href="/me/myphotos"><SiteIcon name="back" /> My photos</Link></div>}
        </main>
      </JhalakPage>
    );
  }

  return (
    <JhalakPage user={user} target={target} publicEvent>
      {user ? <EventGallery key={slug} event={result.event} userId={user.id} /> : (
        <PublicEventGallery key={slug} event={result.event} />
      )}
    </JhalakPage>
  );
}
