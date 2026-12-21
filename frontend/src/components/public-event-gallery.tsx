"use client";

import { useState } from "react";
import EventPhotoSearch, { type GuestEventDetails } from "@/components/event-photo-search";
import MatchedPhotoGrid from "@/components/matched-photo-grid";
import { SiteIcon } from "@/components/site-icon";
import type { GuestPhoto } from "@/lib/guest-activity";

export default function PublicEventGallery({ event }: { event: GuestEventDetails }) {
  const [photos, setPhotos] = useState<GuestPhoto[] | null>(null);
  const [unavailable, setUnavailable] = useState(false);

  return (
    <main className="guest-gallery">
      <section className="gallery-banner">
        <span className="gallery-icon"><SiteIcon name="folder" /></span>
        <h1>{event.name}</h1>
      </section>
      {unavailable ? <p className="gallery-feedback" role="alert">This event link is no longer available.</p> : (
        <>
          <EventPhotoSearch event={event} onResults={setPhotos} onUnavailable={() => {
            setPhotos(null);
            setUnavailable(true);
          }} />
          {photos && (
            <section className="gallery-album" aria-labelledby="matched-photos">
              <div className="gallery-album-heading" role="status">
                <h2 id="matched-photos">Matched photos</h2>
                <span className="gallery-count">{photos.length}</span>
              </div>
              {photos.length > 0 ? <MatchedPhotoGrid slug={event.slug} photos={photos} /> : (
                <p className="gallery-feedback">No matches found. Try searching with a clearer selfie.</p>
              )}
            </section>
          )}
        </>
      )}
    </main>
  );
}
