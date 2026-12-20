"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import EventLinkForm from "@/components/event-link-form";
import { SiteIcon } from "@/components/site-icon";
import { SavedSelfie } from "@/components/saved-selfie";
import { listGuestFolders, type GuestFolder } from "@/lib/api";
import { guestEventPath } from "@/lib/guest-event-path";
import { createClient } from "@/lib/supabase/client";

export default function MyEventFolders({ userId }: { userId: string }) {
  const [events, setEvents] = useState<GuestFolder[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setError("");
    async function load() {
      const { data: { session } } = await createClient().auth.getSession();
      if (!session) throw new Error("Sign in again to open your events.");
      const result = await listGuestFolders(session.access_token);
      if (active) setEvents(result);
    }
    void load().catch(err => {
      if (active) {
        setError(err instanceof Error ? err.message : "Couldn’t open your events.");
        setEvents([]);
      }
    });
    return () => { active = false; };
  }, [userId]);

  return (
    <>
      <div className="photo-setup">
        <SavedSelfie userId={userId} inLibrary />
        <EventLinkForm />
      </div>
      <section className="panel photo-panel photo-events" aria-labelledby="your-events">
        <div className="photo-panel-heading">
          <span className="photo-icon"><SiteIcon name="folder" /></span>
          <h2 id="your-events">Your events</h2>
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        {events === null ? <p className="photo-event-state" role="status"><span className="photo-spinner" />Opening your events…</p> : events.length ? (
          <ul className="photo-event-grid">
            {events.map(event => (
              <li key={event.slug}>
                <Link href={guestEventPath(event.slug)} prefetch={false} className="photo-event-card">
                  <span className="photo-icon"><SiteIcon name="folder" /></span>
                  <h3>{event.name}</h3>
                  <span className="photo-event-action">Open event <SiteIcon name="arrow" /></span>
                </Link>
              </li>
            ))}
          </ul>
        ) : <p className="photo-event-state">Open a link from your organizer to add an event here.</p>}
      </section>
    </>
  );
}
