"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { SavedSelfie } from "@/components/saved-selfie";
import { SiteIcon } from "@/components/site-icon";
import { SITE_NAME } from "@/lib/site-brand";
import { browserSelfie } from "@/lib/test-selfie";
import { createClient } from "@/lib/supabase/client";
import { recordGuestEvent, type GuestPhoto } from "@/lib/guest-activity";

const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api";

export type GuestEventDetails = { name: string; slug: string; ready: boolean; observed_at: string };

export default function EventPhotoSearch({ event, userId, onResults, onUnavailable }: {
  event: GuestEventDetails;
  userId?: string;
  onResults: (photos: GuestPhoto[]) => void;
  onUnavailable: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [selectedSelfie, setSelectedSelfie] = useState<File | null>(null);
  const request = useRef<AbortController | null>(null);

  useEffect(() => () => request.current?.abort(), []);

  async function search(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    const data = new FormData(e.currentTarget);
    setBusy(true);
    setError("");
    try {
      const selfie = userId ? await browserSelfie("guest:" + userId, "load") : selectedSelfie;
      if (controller.signal.aborted) return;
      if (!(selfie instanceof File) || selfie.size === 0) throw new Error("Add a selfie before searching.");
      if (!["image/jpeg", "image/png", "image/webp"].includes(selfie.type) || selfie.size > 8 * 1024 * 1024) {
        throw new Error("Choose a JPEG, PNG, or WebP image up to 8 MB.");
      }
      const headers = new Headers();
      if (userId) {
        const { data: { session } } = await createClient().auth.getSession();
        if (!session) throw new Error("Sign in again to search for photos.");
        headers.set("Authorization", "Bearer " + session.access_token);
      }
      data.set("selfie", selfie);
      const response = await fetch(apiUrl + "/public/events/" + encodeURIComponent(event.slug) + "/search", {
        method: "POST",
        headers,
        body: data,
        signal: controller.signal,
      });
      if (response.status === 404 && !controller.signal.aborted) {
        onUnavailable();
        return;
      }
      const result = await response.json() as { detail?: unknown; match_count: number; photos: GuestPhoto[] };
      if (controller.signal.aborted) return;
      if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Couldn’t search this event.");
      if (userId) recordGuestEvent(userId, { slug: event.slug, name: event.name, matches: result.match_count }, result.photos);
      onResults(result.photos);
    } catch (err) {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : "Couldn’t search this event.");
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return (
    <form className="panel gallery-panel gallery-search" id="find-my-photos" aria-labelledby="gallery-search-title" onSubmit={search}>
      <div className="gallery-search-heading">
        <span className="gallery-icon"><SiteIcon name="search" /></span>
        <h2 id="gallery-search-title">Find my photos</h2>
      </div>
      {event.ready ? (
        <>
          {userId ? <SavedSelfie userId={userId} /> : (
            <div>
              <div className="row">
                <label className="btn">
                  Take a selfie
                  <input className="sr-only" type="file" accept="image/*" capture="user" disabled={busy}
                    onChange={e => {
                      if (e.currentTarget.files?.[0]) setSelectedSelfie(e.currentTarget.files[0]);
                      e.currentTarget.value = "";
                    }} />
                </label>
                <label className="btn">
                  Upload a selfie
                  <input className="sr-only" type="file" accept="image/jpeg,image/png,image/webp" disabled={busy}
                    onChange={e => {
                      if (e.currentTarget.files?.[0]) setSelectedSelfie(e.currentTarget.files[0]);
                      e.currentTarget.value = "";
                    }} />
                </label>
              </div>
              {selectedSelfie && <p className="muted" role="status">{selectedSelfie.name}</p>}
            </div>
          )}
          <label className="check gallery-consent">
            <input type="checkbox" name="privacy_consent" value="true" required />
            <span>I agree to {SITE_NAME} using my selfie to find me in this event.</span>
          </label>
          <div className="row">
            <button type="submit" className="btn primary gallery-button" disabled={busy}>
              <SiteIcon name="search" /> {busy ? "Finding your photos…" : "Find my photos"}
            </button>
          </div>
          {error && <p className="error" role="alert">{error}</p>}
        </>
      ) : <p className="muted">The organizer is still preparing photos for this event.</p>}
    </form>
  );
}
