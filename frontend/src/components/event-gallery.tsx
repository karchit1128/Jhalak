"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import EventPhotoSearch, { type GuestEventDetails } from "@/components/event-photo-search";
import MatchedPhotoGrid from "@/components/matched-photo-grid";
import { SiteIcon } from "@/components/site-icon";
import { joinGuestEvent } from "@/lib/api";
import { currentGuestPhotos, recentGuestEvents, recordGuestEvent, savedGuestPhotoLinks, type GuestPhoto } from "@/lib/guest-activity";
import { createClient } from "@/lib/supabase/client";

const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api";
const availabilityIntervalMs = 15_000;

type PhotoUpdates = {
  ready: boolean;
  new_searchable: number;
  new_indexing: number;
  new_other: number;
  waiting_for_sync: number | null;
};

function photoUpdateMessage(updates: PhotoUpdates) {
  const counts = [
    [updates.new_searchable, "ready to search"],
    [updates.new_indexing, "being indexed"],
    [updates.waiting_for_sync ?? 0, "in Drive waiting to sync"],
    [updates.new_other, "currently not searchable"],
  ] as const;
  const messages = counts.filter(([count]) => count > 0).map(([count, status]) =>
    count + (count === 1 ? " new photo " : " new photos ") + status + "."
  );
  if (updates.waiting_for_sync === null) messages.push("Couldn’t check Google Drive for uploads that haven’t synced yet.");
  return messages.join(" ") || "No new photos found.";
}

export default function EventGallery({ event, userId }: { event: GuestEventDetails; userId: string }) {
  const [openedAt] = useState(() => event.observed_at ?? new Date().toISOString());
  const [ready, setReady] = useState(event.ready);
  const [matches, setMatches] = useState<GuestPhoto[]>([]);
  const [searched, setSearched] = useState(false);
  const [showSearchAgain, setShowSearchAgain] = useState(false);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [checkingUploads, setCheckingUploads] = useState(false);
  const [uploadNotice, setUploadNotice] = useState("");
  const [error, setError] = useState("");
  const [unavailable, setUnavailable] = useState(false);
  const paused = useRef(false);
  const refreshRequest = useRef<AbortController | null>(null);
  const searchVersion = useRef(0);

  useEffect(() => () => refreshRequest.current?.abort(), []);

  const closeGuestEvent = useCallback(() => {
    paused.current = true;
    refreshRequest.current?.abort();
    setCheckingUploads(false);
    setUploadNotice("");
    setMatches([]);
    setUnavailable(true);
  }, []);

  const loadPreviousMatches = useCallback(async (token: string, signal: AbortSignal) => {
    const url = apiUrl + "/public/events/" + encodeURIComponent(event.slug) + "/photos/";
    const headers = { Authorization: "Bearer " + token };
    const response = await fetch(url + "matches", { headers, cache: "no-store", signal });
    if (response.status === 404) return { unavailable: true } as const;
    if (!response.ok) throw new Error("Couldn’t restore your saved matches.");
    const result = await response.json() as { photos: GuestPhoto[] } | null;
    if (result) return { photos: result.photos };

    // Searches made before matches were saved can still have links in the open page.
    const previous = savedGuestPhotoLinks(userId, event.slug);
    if (previous.length === 0) return null;
    const renewed = await fetch(url + "renew", {
      method: "POST",
      headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify({ photos: previous }),
      signal,
    });
    if (renewed.status === 404) return { unavailable: true } as const;
    if (!renewed.ok) throw new Error("Couldn’t restore your previous photo links.");
    return { photos: await renewed.json() as GuestPhoto[] };
  }, [event.slug, userId]);

  const displaySavedMatches = useCallback((photos: GuestPhoto[]) => {
    recordGuestEvent(userId, { slug: event.slug, name: event.name, matches: photos.length }, photos);
    setMatches(photos);
    setSearched(true);
  }, [event.name, event.slug, userId]);

  useEffect(() => {
    const controller = new AbortController();
    const statusUrl = apiUrl + "/public/events/" + encodeURIComponent(event.slug);
    let checking = false;

    async function restoreGuestEvent() {
      const { data: { session } } = await createClient().auth.getSession();
      const restored = session ? await loadPreviousMatches(session.access_token, controller.signal) : null;
      if (controller.signal.aborted || restored?.unavailable) return;
      if (restored?.photos) displaySavedMatches(restored.photos);
      setError(session ? "" : "Sign in again to recover your photo matches.");
      paused.current = false;
      setUnavailable(false);
    }

    async function checkAvailability() {
      if (document.hidden || checking) return;
      checking = true;
      const wasPaused = paused.current;
      try {
        const response = await fetch(statusUrl, { method: "HEAD", cache: "no-store", signal: controller.signal });
        if (controller.signal.aborted) return;
        if (response.status === 404 && !paused.current) closeGuestEvent();
        if (response.status === 204 && wasPaused) await restoreGuestEvent();
      } catch {
        // Keep the last known state if the availability check or renewal fails.
      } finally {
        checking = false;
      }
    }

    const interval = window.setInterval(checkAvailability, availabilityIntervalMs);
    document.addEventListener("visibilitychange", checkAvailability);
    return () => {
      controller.abort();
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", checkAvailability);
    };
  }, [closeGuestEvent, displaySavedMatches, event.slug, loadPreviousMatches]);

  function updateMatches() {
    setMatches(currentGuestPhotos(userId, event.slug));
    setSearched(recentGuestEvents(userId).some(item => item.slug === event.slug));
  }

  useEffect(() => {
    setMatches(currentGuestPhotos(userId, event.slug));
    setSearched(recentGuestEvents(userId).some(item => item.slug === event.slug));
  }, [event.slug, userId]);

  useEffect(() => {
    const controller = new AbortController();
    const version = searchVersion.current;
    setLoading(true);
    setError("");
    async function load() {
      const { data: { session } } = await createClient().auth.getSession();
      if (!session) throw new Error("Sign in again to open this gallery.");
      void joinGuestEvent(session.access_token, event.slug).catch(() => {
        // Opening the gallery can still succeed if saving it to the library fails.
      });
      const previous = await loadPreviousMatches(session.access_token, controller.signal);
      if (controller.signal.aborted || paused.current || version !== searchVersion.current) return;
      if (previous?.unavailable) closeGuestEvent();
      else if (previous?.photos) displaySavedMatches(previous.photos);
    }
    void load().catch(err => {
      if (!controller.signal.aborted && !paused.current) {
        setError(err instanceof Error ? err.message : "Couldn’t load this album.");
      }
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [closeGuestEvent, displaySavedMatches, event.slug, loadPreviousMatches]);

  async function refresh() {
    if (refreshRequest.current) return;
    const controller = new AbortController();
    refreshRequest.current = controller;
    const version = searchVersion.current;
    setShowSearchAgain(true);
    setRevision(current => current + 1);
    setCheckingUploads(true);
    setUploadNotice("");
    try {
      const { data: { session } } = await createClient().auth.getSession();
      if (!session) {
        setUploadNotice("Sign in again to check for new photos.");
        return;
      }
      const query = new URLSearchParams({ since: openedAt });
      const restoring = loadPreviousMatches(session.access_token, controller.signal).then(previous => {
        if (controller.signal.aborted || paused.current || version !== searchVersion.current) return;
        if (previous?.unavailable) closeGuestEvent();
        else if (previous?.photos) displaySavedMatches(previous.photos);
      }).catch(() => {
        if (!controller.signal.aborted && version === searchVersion.current) setError("Couldn’t reload your saved matches. Try Refresh again.");
      });
      const [response] = await Promise.all([
        fetch(apiUrl + "/public/events/" + encodeURIComponent(event.slug) + "/photo-updates?" + query, {
          headers: { Authorization: "Bearer " + session.access_token },
          cache: "no-store",
          signal: controller.signal,
        }),
        restoring,
      ]);
      if (controller.signal.aborted) return;
      if (response.status === 404) {
        closeGuestEvent();
        return;
      }
      if (!response.ok) throw new Error("Couldn’t check for new photos.");
      const updates = await response.json() as PhotoUpdates;
      if (controller.signal.aborted) return;
      setReady(updates.ready);
      setUploadNotice(photoUpdateMessage(updates));
    } catch {
      if (!controller.signal.aborted) setUploadNotice("Couldn’t check for new photos. Try Refresh again.");
    } finally {
      refreshRequest.current = null;
      if (!controller.signal.aborted) setCheckingUploads(false);
    }
  }

  function showResults() {
    searchVersion.current += 1;
    updateMatches();
    setShowSearchAgain(false);
  }

  if (unavailable) {
    return (
      <main className="guest-gallery panel gallery-panel">
        <h1 className="gallery-state-title">{event.name}</h1>
        <p className="muted" role="alert">This event link is no longer available. This page will reopen automatically if the organizer restores access.</p>
        <div className="row"><Link href="/me/myphotos" className="btn gallery-button"><SiteIcon name="back" /> My photos</Link></div>
      </main>
    );
  }

  const showSearchForm = showSearchAgain || (!loading && matches.length === 0);

  return (
    <main className="guest-gallery">
      <div className="row gallery-navigation">
        <Link href="/me/myphotos" className="btn gallery-button"><SiteIcon name="back" /> My photos</Link>
        <button type="button" className="btn gallery-button gallery-refresh" onClick={refresh}
          aria-busy={checkingUploads} disabled={loading || checkingUploads}>
          <SiteIcon name="refresh" /> {checkingUploads ? "Checking for new photos…" : "Refresh"}
        </button>
      </div>
      <section className="gallery-banner">
        <span className="gallery-icon"><SiteIcon name="folder" /></span>
        <h1>{event.name}</h1>
      </section>
      {error && <p className="gallery-feedback error" role="alert">{error}</p>}
      <div className="gallery-live" role="status">
        {checkingUploads && <span className="sr-only">Checking for new photos…</span>}
        {uploadNotice && <p className="gallery-feedback">{uploadNotice}</p>}
      </div>
      {showSearchForm && (
        <EventPhotoSearch key={revision} event={{ ...event, ready }} userId={userId} onResults={showResults} onUnavailable={closeGuestEvent} />
      )}
      <section className="gallery-album" aria-labelledby="matched-photos">
        <div className="gallery-album-heading">
          <h2 id="matched-photos">My photos</h2>
          {(!loading || matches.length > 0) && (
            <span className="gallery-count">{matches.length}<span className="sr-only"> matched photos</span></span>
          )}
        </div>
        {loading && matches.length === 0 && <p className="gallery-feedback" role="status">Loading matched photos…</p>}
        {matches.length > 0 ? (
          <MatchedPhotoGrid slug={event.slug} photos={matches} />
        ) : !loading && searched && <p className="gallery-feedback">No matches to show. Use Find my photos to search again.</p>}
      </section>
    </main>
  );
}
