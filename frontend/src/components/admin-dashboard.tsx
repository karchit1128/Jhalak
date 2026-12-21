"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { JhalakPage, SignIn } from "@/components/jhalak-ui";
import GuestLinkQr from "@/components/guest-link-qr";
import { SiteIcon } from "@/components/site-icon";
import { guestPhotosPath, organizerEventPath } from "@/lib/guest-event-path";
import { googleSignIn } from "@/lib/google-sign-in";
import { SITE_NAME } from "@/lib/site-brand";
import type { SiteUser } from "@/lib/site-user";
import {
  checkDriveFolder,
  createEvent,
  listDriveFolders,
  type DashboardStats,
  type DriveFolderListResponse,
  deleteEvent,
  deleteGuestSearch,
  listEvents,
  permanentlyDeleteEvent,
  reindexEvent,
  restoreEvent,
  retryFailedPhotos,
  setEventPublished,
  syncEvent,
  getMe,
  getOrganizerDashboard,
  type EventListResponse,
  type Event,
  type GuestSearch,
  type Photographer,
} from "@/lib/api";
import { createClient } from "@/lib/supabase/client";

function progressPercent(event: Event) {
  if (!event.photos_total) return 0;
  return Math.round((event.photos_indexed / event.photos_total) * 100);
}

function eventStatus(event: Event) {
  if (event.status === "archived") {
    return { label: "Archived", className: "is-neutral" };
  }
  if (event.sync_status === "queued") {
    return { label: "Sync queued", className: "is-progress" };
  }
  if (event.sync_status === "failed" || event.sync_status === "retry") {
    return { label: "Sync failed", className: "is-warning" };
  }
  if (event.photos_failed > 0) {
    return { label: "Needs review", className: "is-warning" };
  }
  if (event.photos_searchable > 0 && event.photos_indexed === event.photos_total) {
    return { label: "Ready", className: "is-ready" };
  }
  if (event.photos_processing > 0 || event.photos_pending > 0) {
    return { label: "Indexing", className: "is-progress" };
  }
  return { label: "Setup", className: "is-neutral" };
}

export default function AdminDashboard({ organizer, siteUser }: {
  siteUser: SiteUser;
  organizer?: { view: "new" } | { view: "event"; slug: string };
}) {
  const router = useRouter();
  const organizerTarget = organizer?.view === "event" ? organizerEventPath(organizer.slug)
    : organizer?.view === "new" ? "/dashboard/new" : "/dashboard";
  const managedSlug = organizer?.view === "event" ? organizer.slug : undefined;
  const newEvent = organizer?.view === "new";
  const supabase = useMemo(() => createClient(), []);
  const [photographer, setPhotographer] = useState<Photographer | null>(null);
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [events, setEvents] = useState<Event[]>([]);
  const [guestSearches, setGuestSearches] = useState<GuestSearch[]>([]);
  const guestPageRef = useRef(1);
  const refreshRequest = useRef<AbortController | null>(null);
  const [guestPage, setGuestPage] = useState(1);
  const [guestHasMore, setGuestHasMore] = useState(false);
  const [workerSeenAt, setWorkerSeenAt] = useState<string | null>(null);
  const [eventView, setEventView] = useState<"active" | "archived">("active");
  const eventViewRef = useRef<"active" | "archived">("active");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [changingGuestLink, setChangingGuestLink] = useState(false);
  const [creating, setCreating] = useState(false);
  const [syncingEventId, setSyncingEventId] = useState<string | null>(null);
  const [reindexingEventId, setReindexingEventId] = useState<string | null>(null);
  const [deletingEventId, setDeletingEventId] = useState<string | null>(null);
  const [drivePickerOpen, setDrivePickerOpen] = useState(false);
  const drivePickerDialog = useRef<HTMLDialogElement>(null);
  const [drivePickerLoading, setDrivePickerLoading] = useState(false);
  const [drivePickerState, setDrivePickerState] = useState<DriveFolderListResponse | null>(null);
  const guestSearchesDialog = useRef<HTMLDialogElement>(null);

  const [eventName, setEventName] = useState("");
  const [driveFolderId, setDriveFolderId] = useState("");
  const [selectedFolderName, setSelectedFolderName] = useState("");
  const [includeSubfolders, setIncludeSubfolders] = useState(false);
  const [checkingFolder, setCheckingFolder] = useState(false);
  const readyPercent = useMemo(() => {
    if (!stats?.photos_total) return 0;
    return Math.round((stats.photos_indexed / stats.photos_total) * 100);
  }, [stats]);

  const hasActiveIndexing = useMemo(
    () => events.some((event) => event.photos_pending > 0 || event.photos_processing > 0 || event.sync_status === "queued"),
    [events]
  );

  const applyEventData = useCallback((data: EventListResponse) => {
    setStats(data.stats);
    setEvents(data.events);
    setGuestSearches(data.guest_searches);
    setGuestHasMore(data.guest_searches_has_more);
    setWorkerSeenAt(data.worker_seen_at);
  }, []);

  const refreshEventData = useCallback(
    async (silent = false, statusOverride?: "active" | "archived") => {
      if (newEvent) return;
      const previous = refreshRequest.current;
      if (previous && silent && !statusOverride) return;
      previous?.abort();
      const controller = new AbortController();
      refreshRequest.current = controller;
      try {
        const { data: { session } } = await supabase.auth.getSession();
        if (!session?.access_token) throw new Error("No active session. Please sign in again.");
        if (controller.signal.aborted) return;
        const status = managedSlug ? "all" : statusOverride ?? eventViewRef.current;
        const eventData = await listEvents(session.access_token, status, guestPageRef.current, managedSlug, controller.signal);
        if (controller.signal.aborted) return;
        applyEventData(eventData);
      } catch (err) {
        if (!silent && !controller.signal.aborted) {
          setError(err instanceof Error ? err.message : "Failed to refresh dashboard");
        }
      } finally {
        if (refreshRequest.current === controller) refreshRequest.current = null;
      }
    },
    [applyEventData, managedSlug, newEvent, supabase.auth]
  );

  const loadDashboard = useCallback(async (signal: AbortSignal) => {
    setLoading(true);
    setError(null);
    setNotice(null);

    try {
      const { data: { session } } = await supabase.auth.getSession();
      if (signal.aborted) return;
      if (!session?.access_token) throw new Error("No active session. Please sign in again.");

      if (newEvent) {
        const profile = await getMe(session.access_token, signal);
        if (signal.aborted) return;
        setPhotographer(profile);
      } else {
        const status = managedSlug ? "all" : eventViewRef.current;
        const data = await getOrganizerDashboard(session.access_token, status, guestPageRef.current, managedSlug, signal);
        if (signal.aborted) return;
        setPhotographer(data.photographer);
        applyEventData(data);
      }

      if (new URLSearchParams(window.location.search).get("error") === "drive_failed") {
        setError("Google Drive couldn’t connect. Reconnect Google Drive and allow read access.");
      }
    } catch (err) {
      if (!signal.aborted) setError(err instanceof Error ? err.message : "Failed to load dashboard");
    } finally {
      if (!signal.aborted) setLoading(false);
    }
  }, [applyEventData, managedSlug, newEvent, supabase.auth]);

  useEffect(() => {
    const controller = new AbortController();
    void loadDashboard(controller.signal);
    return () => {
      controller.abort();
      refreshRequest.current?.abort();
    };
  }, [loadDashboard]);

  useEffect(() => {
    if (eventViewRef.current === eventView) return;
    eventViewRef.current = eventView;
    guestPageRef.current = 1;
    setGuestPage(1);
    if (photographer) {
      void refreshEventData(true, eventView);
    }
  }, [eventView, photographer, refreshEventData]);

  useEffect(() => {
    if (!photographer || newEvent) return;

    const refreshIfVisible = () => {
      if (!document.hidden) {
        void refreshEventData(true);
      }
    };
    const handleVisibilityChange = () => {
      if (!document.hidden) {
        void refreshEventData(true);
      }
    };
    const intervalId = window.setInterval(refreshIfVisible, hasActiveIndexing ? 3000 : 30000);

    window.addEventListener("focus", refreshIfVisible);
    document.addEventListener("visibilitychange", handleVisibilityChange);

    return () => {
      window.clearInterval(intervalId);
      window.removeEventListener("focus", refreshIfVisible);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
    };
  }, [hasActiveIndexing, newEvent, photographer, refreshEventData]);

  useEffect(() => {
    const dialog = drivePickerDialog.current;
    if (!dialog) return;
    if (!drivePickerOpen) {
      if (dialog.open) dialog.close();
      return;
    }
    if (!dialog.open) dialog.showModal();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    return () => {
      document.body.style.overflow = previousOverflow;
    };
  }, [drivePickerOpen]);

  async function handleSignIn() {
    setError(null);
    try {
      await googleSignIn(organizerTarget, true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t open Google sign-in.");
    }
  }

  async function handleCreateEvent(e: React.FormEvent) {
    e.preventDefault();
    const {
      data: { session },
    } = await supabase.auth.getSession();
    if (!session) return;

    setCreating(true);
    setError(null);
    setNotice(null);
    try {
      const created = await createEvent(session.access_token, {
        name: eventName,
        drive_folder_id: driveFolderId,
        include_subfolders: includeSubfolders,
      });
      setEventName("");
      setDriveFolderId("");
      setSelectedFolderName("");
      setIncludeSubfolders(false);
      router.push(organizerEventPath(created.slug));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create event");
    } finally {
      setCreating(false);
    }
  }

  async function handleDeleteEvent(eventId: string) {
    const {
      data: { session },
    } = await supabase.auth.getSession();
    if (!session) return;

    try {
      await deleteEvent(session.access_token, eventId);
      await refreshEventData();
      setNotice("Event archived.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete event");
    }
  }

  async function handleDeleteGuestSearch(sessionId: string) {
    const confirmed = window.confirm("Delete this guest's contact and search record?");
    if (!confirmed) return;
    const {
      data: { session },
    } = await supabase.auth.getSession();
    if (!session) return;

    try {
      await deleteGuestSearch(session.access_token, sessionId);
      await refreshEventData();
      setNotice("Guest search record deleted.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete guest search");
    }
  }

  async function handleRestoreEvent(eventId: string) {
    const {
      data: { session },
    } = await supabase.auth.getSession();
    if (!session) return;

    try {
      await restoreEvent(session.access_token, eventId);
      await refreshEventData();
      setNotice("Event restored.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to restore event");
    }
  }

  async function handlePermanentDeleteEvent(event: Event) {
    const confirmed = window.confirm(
      `Permanently delete “${event.name}” from ${SITE_NAME}? This removes the guest link, all ${event.photos_total} photo records, saved faces, previews, and guest search history. The original photos remain in Google Drive. This cannot be undone in ${SITE_NAME}.`
    );
    if (!confirmed) return;

    const {
      data: { session },
    } = await supabase.auth.getSession();
    if (!session) return;

    setDeletingEventId(event.id);
    setError(null);
    setNotice(null);
    try {
      await permanentlyDeleteEvent(session.access_token, event.id);
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to permanently delete event");
    } finally {
      setDeletingEventId(null);
    }
  }

  async function handleSyncEvent(eventId: string) {
    const {
      data: { session },
    } = await supabase.auth.getSession();
    if (!session) return;

    setSyncingEventId(eventId);
    setError(null);
    setNotice(null);
    try {
      await syncEvent(session.access_token, eventId);
      await refreshEventData();
      setNotice("Drive sync queued. This card will update when it finishes.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to sync event photos");
    } finally {
      setSyncingEventId(null);
    }
  }

  async function handleReindexEvent(eventId: string) {
    const {
      data: { session },
    } = await supabase.auth.getSession();
    if (!session) return;

    setReindexingEventId(eventId);
    setError(null);
    setNotice(null);
    try {
      const result = await reindexEvent(session.access_token, eventId);
      await refreshEventData();
      setNotice(`Queued ${result.queued} photos for full reindex.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to queue photo indexing");
    } finally {
      setReindexingEventId(null);
    }
  }

  async function loadDriveFolders(parentId?: string, pageToken?: string) {
    const {
      data: { session },
    } = await supabase.auth.getSession();
    if (!session) return;

    setDrivePickerOpen(true);
    setDrivePickerLoading(true);
    setError(null);
    try {
      const response = await listDriveFolders(session.access_token, parentId, pageToken);
      setDrivePickerState(previous => pageToken && previous ? { ...response, folders: [...previous.folders, ...response.folders] } : response);
    } catch (err) {
      setDrivePickerOpen(false);
      setError(err instanceof Error ? err.message : "Failed to browse Google Drive");
    } finally {
      setDrivePickerLoading(false);
    }
  }

  async function handleCheckFolder() {
    const { data: { session } } = await supabase.auth.getSession();
    if (!session) return;
    setCheckingFolder(true);
    setError(null);
    try {
      const folder = await checkDriveFolder(session.access_token, driveFolderId);
      if (organizer?.view === "new") setEventName(previous => previous.trim() ? previous : folder.name.trim());
      setSelectedFolderName(`${folder.name} · ${folder.has_more ? "at least " : ""}${folder.photos} supported photos in this folder`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t check this Drive folder.");
    } finally {
      setCheckingFolder(false);
    }
  }

  async function toggleGuestLink(event: Event) {
    setChangingGuestLink(true);
    setError(null);
    try {
      const { data: { session } } = await supabase.auth.getSession();
      if (!session) throw new Error("Sign in again to update the event link.");
      const updated = await setEventPublished(session.access_token, event.id, !event.published);
      setEvents(current => current.map(item => item.id === event.id ? updated : item));
      setNotice(updated.published ? "Guest link is ready to share." : "Guest link is off.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t update the event link.");
    } finally {
      setChangingGuestLink(false);
    }
  }

  async function copyGuestLink(url: string) {
    try {
      await navigator.clipboard.writeText(url);
      setNotice("Event link copied.");
    } catch {
      setError("Couldn’t copy the link. Select and copy it from the field.");
    }
  }

  async function retryEventPhotos(event: Event) {
    const { data: { session } } = await supabase.auth.getSession();
    if (!session) return;
    setError(null);
    try {
      const { queued } = await retryFailedPhotos(session.access_token, event.id);
      setNotice("Queued " + queued + " failed photos for another try.");
      await refreshEventData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t retry failed photos.");
    }
  }

  function changeGuestPage(page: number) {
    guestPageRef.current = page;
    setGuestPage(page);
    void refreshEventData();
  }

  function handleChooseFolder(folderId: string, folderName: string) {
    setDriveFolderId(folderId);
    setSelectedFolderName(folderName);
    setDrivePickerOpen(false);
  }

  if (organizer) {
    const managedEvent = organizer.view === "event" ? events.find(event => event.slug === organizer.slug) : null;
    const status = managedEvent ? eventStatus(managedEvent) : null;
    const guestUrl = managedEvent?.public_url && new URL(guestPhotosPath(managedEvent.slug), managedEvent.public_url).href;
    return (
      <JhalakPage user={photographer ? siteUser : null} target={organizerTarget}>
        {loading ? (
          <p className="panel dashboard-state dashboard-loading" role="status">
            {organizer.view === "new" ? "Loading new event form…" : "Loading event…"}
          </p>
        ) : !photographer ? (
          <section className="panel dashboard-state">
            <h2>Sign in to continue</h2>
            {error && <p className="error" role="alert">{error}</p>}
            <SignIn target={organizerTarget} driveAccess />
          </section>
        ) : (
          <>
            {organizer.view === "new" ? (
              <main className="organizer-dashboard new-event-page">
                <div className="row">
                  <Link href="/dashboard" className="btn dashboard-button"><SiteIcon name="back" /> Your events</Link>
                </div>
                <section className="dashboard-banner">
                  <div className="dashboard-heading">
                    <span className="dashboard-icon"><SiteIcon name="plus" /></span>
                    <div>
                      <h1>New event</h1>
                      <p className="muted">Create a shareable gallery from a Google Drive folder.</p>
                    </div>
                  </div>
                </section>
                {error && <p className="new-event-feedback error" role="alert">{error}</p>}
                {notice && <p className="new-event-feedback" role="status">{notice}</p>}
                {!photographer.has_drive_access && (
                  <div className="row new-event-feedback drive-connect">
                    <p>Connect Google Drive to use your event folders.</p>
                    <button type="button" onClick={handleSignIn} className="btn dashboard-button">
                      <SiteIcon name="link" /> Connect Google Drive
                    </button>
                  </div>
                )}
                <form className="new-event-form" onSubmit={handleCreateEvent}>
                  <section className="panel new-event-panel" aria-labelledby="event-source-title">
                    <div className="new-event-heading">
                      <span className="dashboard-icon"><SiteIcon name="folder" /></span>
                      <h2 id="event-source-title">Google Drive folder</h2>
                    </div>
                    <label className="field">
                      <span>Folder link</span>
                      <input required disabled={creating || checkingFolder} value={driveFolderId}
                        onChange={e => { setDriveFolderId(e.target.value); setSelectedFolderName(""); }}
                        placeholder="https://drive.google.com/drive/folders/…" autoCapitalize="none" spellCheck={false} />
                    </label>
                    <div className="row">
                      <button type="button" className="btn dashboard-button" disabled={!driveFolderId || checkingFolder || creating} onClick={handleCheckFolder}>
                        <SiteIcon name="search" /> {checkingFolder ? "Checking…" : "Check folder"}
                      </button>
                      <button type="button" className="btn dashboard-button" onClick={() => loadDriveFolders()}
                        disabled={drivePickerLoading || creating || checkingFolder}>
                        <SiteIcon name="folder" /> {drivePickerLoading ? "Loading folders…" : "Browse Drive"}
                      </button>
                    </div>
                    {selectedFolderName && (
                      <p className="new-event-feedback drive-selected" role="status"><SiteIcon name="check" />{selectedFolderName}</p>
                    )}
                    <label className="check new-event-check">
                      <input type="checkbox" checked={includeSubfolders} onChange={e => setIncludeSubfolders(e.target.checked)} />
                      <span>Include photos in subfolders</span>
                    </label>
                  </section>
                  <section className="panel new-event-panel" aria-labelledby="event-details-title">
                    <div className="new-event-heading">
                      <span className="dashboard-icon"><SiteIcon name="photos" /></span>
                      <h2 id="event-details-title">Event details</h2>
                    </div>
                    <label className="field">
                      <span>Event name</span>
                      <input required maxLength={255} value={eventName} onChange={e => setEventName(e.target.value)} placeholder="Fresher Party 2026" />
                    </label>
                    <label className="check new-event-check">
                      <input type="checkbox" required />
                      <span>I have permission to share these photos and will tell guests how face search works.</span>
                    </label>
                  </section>
                  <div className="row new-event-submit">
                    <button type="submit" className="btn primary dashboard-button" disabled={creating || checkingFolder}>
                      <SiteIcon name="plus" /> {creating ? "Creating…" : "Create event"}
                    </button>
                  </div>
                </form>
                <dialog ref={drivePickerDialog} className="drive-picker" aria-labelledby="drive-picker-title"
                  onClose={() => setDrivePickerOpen(false)}
                  onClick={event => { if (event.target === event.currentTarget) event.currentTarget.close(); }}>
                  <header className="drive-picker-header">
                    <div className="new-event-heading">
                      <span className="dashboard-icon"><SiteIcon name="folder" /></span>
                      <div>
                        <h2 id="drive-picker-title">Browse Drive</h2>
                        {drivePickerState && <p className="muted">{drivePickerState.current_folder_name}</p>}
                      </div>
                    </div>
                    <div className="row">
                      {drivePickerState?.parent_folder_id && (
                        <button type="button" className="btn dashboard-button" disabled={drivePickerLoading}
                          onClick={() => loadDriveFolders(drivePickerState.parent_folder_id ?? undefined)}>
                          <SiteIcon name="back" /> Up one level
                        </button>
                      )}
                      <button type="button" className="btn dashboard-button" onClick={() => drivePickerDialog.current?.close()}>
                        <SiteIcon name="close" /> Close
                      </button>
                    </div>
                  </header>
                  <div className="drive-picker-body" aria-busy={drivePickerLoading}>
                    {drivePickerLoading && <p className="new-event-feedback" role="status">Loading Drive folders…</p>}
                    {!drivePickerLoading && drivePickerState?.folders.length === 0 && (
                      <p className="new-event-feedback">No subfolders found here.</p>
                    )}
                    {drivePickerState && drivePickerState.folders.length > 0 && (
                      <ul className="drive-folder-grid">
                        {drivePickerState.folders.map(folder => (
                          <li key={folder.id} className="drive-folder-card">
                            <h3>{folder.name}</h3>
                            <div className="row" role="group" aria-label={folder.name}>
                              <button type="button" className="btn dashboard-button" disabled={drivePickerLoading}
                                onClick={() => loadDriveFolders(folder.id)}>Open <SiteIcon name="arrow" /></button>
                              <button type="button" className="btn dashboard-button primary" disabled={drivePickerLoading}
                                onClick={() => handleChooseFolder(folder.id, folder.name)}><SiteIcon name="check" /> Select folder</button>
                            </div>
                          </li>
                        ))}
                      </ul>
                    )}
                    {drivePickerState?.next_page_token && (
                      <div className="row">
                        <button type="button" className="btn dashboard-button" disabled={drivePickerLoading}
                          onClick={() => loadDriveFolders(drivePickerState.current_folder_id, drivePickerState.next_page_token ?? undefined)}>
                          Load more folders
                        </button>
                      </div>
                    )}
                  </div>
                </dialog>
              </main>
            ) : managedEvent ? (
              <main className="organizer-dashboard manage-event">
                <div className="row">
                  <Link href="/dashboard" className="btn dashboard-button"><SiteIcon name="back" /> Your events</Link>
                </div>
                <section className="dashboard-banner">
                  <div className="dashboard-heading">
                    <span className="dashboard-icon"><SiteIcon name={managedEvent.status === "archived" ? "archive" : "folder"} /></span>
                    <h1>{managedEvent.name}</h1>
                  </div>
                  {status && <span className={`dashboard-event-status ${status.className}`}>{status.label}</span>}
                </section>
                {error && <p className="manage-notice error" role="alert">{error}</p>}
                {notice && <p className="manage-notice" role="status">{notice}</p>}
                {stats && (
                  <dl className="manage-stats" aria-label="Event statistics">
                    {([
                      ["Indexed", managedEvent.photos_indexed, managedEvent.photos_total + " synced photos", "photos"],
                      ["Searches", stats.searches_total, "Guest searches completed", "search"],
                      ["Matches", stats.matches_total, "Photos returned to guests", "user"],
                      ["Ready", readyPercent + "%", "Photos indexed", "check"],
                    ] as const).map(([label, value, detail, icon]) => (
                      <div className="panel manage-panel manage-stat" key={label}>
                        <dt><span className="dashboard-icon"><SiteIcon name={icon} /></span>{label}</dt>
                        <dd><strong>{value}</strong><span className="muted">{detail}</span></dd>
                      </div>
                    ))}
                  </dl>
                )}
                <div className="manage-overview">
                  <section className="panel manage-panel" aria-labelledby="manage-photos-title">
                    <div className="manage-heading">
                      <span className="dashboard-icon"><SiteIcon name="photos" /></span>
                      <div>
                        <h2 id="manage-photos-title">Photo readiness</h2>
                        <p className="muted">{managedEvent.photos_indexed} of {managedEvent.photos_total} indexed</p>
                      </div>
                    </div>
                    <progress className="event-readiness" aria-label="Indexing progress" value={progressPercent(managedEvent)} max={100} />
                    <dl className="manage-index-counts">
                      {[
                        ["Searchable", managedEvent.photos_searchable],
                        ["No face found", managedEvent.photos_no_face],
                        ["Waiting", managedEvent.photos_pending],
                        ["Processing", managedEvent.photos_processing],
                        ["Failed", managedEvent.photos_failed],
                      ].map(([label, count]) => <div key={label}><dt>{label}</dt><dd>{count}</dd></div>)}
                    </dl>
                    {(managedEvent.last_synced_at || managedEvent.last_searched_at || workerSeenAt) && (
                    <div className="manage-timestamps muted">
                      {managedEvent.last_synced_at && <p>Last Drive sync {new Date(managedEvent.last_synced_at).toLocaleString()}</p>}
                      {managedEvent.last_searched_at && <p>Last guest search {new Date(managedEvent.last_searched_at).toLocaleString()}</p>}
                      {workerSeenAt && <p>Indexing worker last seen {new Date(workerSeenAt).toLocaleString()}</p>}
                    </div>
                    )}
                    {managedEvent.failed_photos.length > 0 && (
                      <details>
                        <summary className="cursor-pointer">Failed photos</summary>
                        <ul className="muted mt-2 grid gap-1 text-sm">
                          {managedEvent.failed_photos.map((photo, index) => (
                            <li className="break-words" key={index}>{photo.filename} · {photo.reason}</li>
                          ))}
                        </ul>
                      </details>
                    )}
                    {managedEvent.sync_error && <p className="manage-notice error">{managedEvent.sync_error}</p>}
                    {managedEvent.status === "active" && (
                      <div className="row">
                        {(managedEvent.sync_error || !photographer.has_drive_access) && (
                          <button type="button" className="btn dashboard-button" onClick={handleSignIn}><SiteIcon name="link" /> Reconnect Google Drive</button>
                        )}
                        <button type="button" className="btn primary dashboard-button" disabled={syncingEventId === managedEvent.id || managedEvent.sync_status === "queued"} onClick={() => handleSyncEvent(managedEvent.id)}>
                          <SiteIcon name="refresh" /> {managedEvent.sync_status === "queued" ? "Drive sync queued" : syncingEventId === managedEvent.id ? "Queuing sync…" : "Sync Drive photos"}
                        </button>
                        <button type="button" className="btn dashboard-button" disabled={reindexingEventId === managedEvent.id} onClick={() => handleReindexEvent(managedEvent.id)}>
                          <SiteIcon name="search" /> {reindexingEventId === managedEvent.id ? "Queuing reindex…" : "Reindex all photos"}
                        </button>
                        {!!managedEvent.photos_failed && <button type="button" className="btn dashboard-button" onClick={() => retryEventPhotos(managedEvent)}><SiteIcon name="refresh" /> Retry failed photos</button>}
                      </div>
                    )}
                  </section>
                  {managedEvent.status === "active" && (
                    <section className="panel manage-panel" aria-labelledby="manage-share-title">
                      <div className="manage-heading">
                        <span className="dashboard-icon"><SiteIcon name="link" /></span>
                        <h2 id="manage-share-title">Share event</h2>
                        <span className="manage-link-status" data-published={managedEvent.published}>{managedEvent.published ? "Link on" : "Link off"}</span>
                      </div>
                      {guestUrl && (
                        <label className="field">
                          <span>Event link</span>
                          <input readOnly value={guestUrl} onFocus={e => e.currentTarget.select()} />
                        </label>
                      )}
                      <div className="row">
                        {guestUrl && <button type="button" className="btn primary dashboard-button" onClick={() => copyGuestLink(guestUrl)}><SiteIcon name="copy" /> Copy event link</button>}
                        <button type="button" className="btn dashboard-button" disabled={changingGuestLink || (!managedEvent.published && !managedEvent.photos_searchable && !managedEvent.gallery_browsing)}
                          onClick={() => toggleGuestLink(managedEvent)}>
                          {managedEvent.published ? "Turn off guest link" : "Publish guest link"}
                        </button>
                      </div>
                      {guestUrl && <GuestLinkQr key={guestUrl} url={guestUrl} slug={managedEvent.slug} />}
                      {!managedEvent.published && !managedEvent.photos_searchable && !managedEvent.gallery_browsing && <p className="muted">Publish once photos are searchable.</p>}
                    </section>
                  )}
                </div>
                <section className="panel manage-panel manage-guest-summary" aria-labelledby="guest-summary-title">
                  <div className="manage-heading">
                    <span className="dashboard-icon"><SiteIcon name="user" /></span>
                    <div>
                      <h2 id="guest-summary-title">Guest searches</h2>
                      <p className="muted">{managedEvent.search_count} search {managedEvent.search_count === 1 ? "record" : "records"} for this event.</p>
                    </div>
                  </div>
                  <div className="row">
                    <button type="button" className="btn dashboard-button" disabled={managedEvent.search_count === 0}
                      onClick={() => guestSearchesDialog.current?.showModal()}>View all guests <SiteIcon name="arrow" /></button>
                  </div>
                </section>
                <section className="panel manage-panel manage-event-actions" aria-labelledby="manage-actions-title">
                  <div className="manage-heading">
                    <span className="dashboard-icon"><SiteIcon name="archive" /></span>
                    <h2 id="manage-actions-title">Event management</h2>
                  </div>
                  <div className="row">
                    {managedEvent.status === "active" ? (
                      <button type="button" className="btn dashboard-button" onClick={() => handleDeleteEvent(managedEvent.id)}><SiteIcon name="archive" /> Archive event</button>
                    ) : (
                      <button type="button" className="btn dashboard-button" onClick={() => handleRestoreEvent(managedEvent.id)}><SiteIcon name="refresh" /> Restore event</button>
                    )}
                    <button type="button" className="btn dashboard-button event-delete" disabled={deletingEventId !== null}
                      onClick={() => handlePermanentDeleteEvent(managedEvent)}>
                      <SiteIcon name="trash" /> {deletingEventId === managedEvent.id ? "Deleting…" : "Delete event permanently"}
                    </button>
                  </div>
                </section>
                <dialog ref={guestSearchesDialog} className="manage-guest-dialog" aria-labelledby="guest-searches-title"
                  onClick={event => { if (event.target === event.currentTarget) event.currentTarget.close(); }}>
                  <div className="manage-guest-body">
                    <header className="manage-dialog-header">
                      <div className="manage-heading">
                        <span className="dashboard-icon"><SiteIcon name="user" /></span>
                        <div>
                          <h2 id="guest-searches-title">Guest searches</h2>
                          <p className="muted">Page {guestPage} · {guestSearches.length} {guestSearches.length === 1 ? "record" : "records"}</p>
                        </div>
                      </div>
                      <button type="button" className="btn dashboard-button" onClick={() => guestSearchesDialog.current?.close()}>
                        <SiteIcon name="close" /> Close
                      </button>
                    </header>
                    {error && <p className="manage-notice error" role="alert">{error}</p>}
                    {notice && <p className="manage-notice" role="status">{notice}</p>}
                    {guestSearches.length === 0 ? (
                      <p className="manage-notice">No guest searches on this page.</p>
                    ) : (
                      <div className="manage-table-scroll" tabIndex={0} role="region" aria-label="Guest search results">
                        <table className="manage-guests-table" aria-label="Guest search records">
                          <thead><tr><th>Guest</th><th>Contact</th><th>Matches</th><th>When</th><th>Action</th></tr></thead>
                          <tbody>
                            {guestSearches.map(search => (
                              <tr key={search.id}>
                                <th scope="row">
                                  {search.guest_name || "Guest"}
                                  <p className="muted">ID {search.id.slice(0, 8).toUpperCase()}</p>
                                </th>
                                <td className="muted">
                                  <p>{search.guest_email || "No email"}</p>
                                  <p>{search.guest_phone || "No phone"}</p>
                                </td>
                                <td>{search.match_count}</td>
                                <td><time dateTime={search.searched_at}>{new Date(search.searched_at).toLocaleString()}</time></td>
                                <td>
                                  <button type="button" className="btn dashboard-button event-delete"
                                    aria-label={`Delete search record for ${search.guest_name || "guest"}`}
                                    onClick={() => void handleDeleteGuestSearch(search.id)}><SiteIcon name="trash" /> Delete</button>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                    <div className="row manage-guest-pages">
                      <button type="button" className="btn dashboard-button" disabled={guestPage <= 1}
                        onClick={() => changeGuestPage(guestPage - 1)}><SiteIcon name="back" /> Previous page</button>
                      <button type="button" className="btn dashboard-button" disabled={!guestHasMore}
                        onClick={() => changeGuestPage(guestPage + 1)}>Next page <SiteIcon name="arrow" /></button>
                    </div>
                  </div>
                </dialog>
              </main>
            ) : (
              <main className="organizer-dashboard panel dashboard-state">
                <h2>Event not found</h2>
                {error && <p className="manage-notice error" role="alert">{error}</p>}
                <div className="row"><Link className="btn dashboard-button" href="/dashboard"><SiteIcon name="back" /> Your events</Link></div>
              </main>
            )}
          </>
        )}
      </JhalakPage>
    );
  }

  if (loading || !photographer) {
    return (
      <JhalakPage user={loading ? siteUser : null} target="/dashboard">
        {loading ? <p className="panel dashboard-state dashboard-loading" role="status">Loading your events…</p> : (
          <section className="panel dashboard-state">
            <h2>Sign in to continue</h2>
            {error && <p className="error" role="alert">{error}</p>}
            <SignIn target="/dashboard" driveAccess />
          </section>
        )}
      </JhalakPage>
    );
  }

  return (
    <JhalakPage user={siteUser} target="/dashboard">
      <main className="organizer-dashboard">
        <section className="dashboard-banner">
          <div className="dashboard-heading">
            <span className="dashboard-icon"><SiteIcon name="folder" /></span>
            <h1>Your events</h1>
          </div>
          <Link className="btn primary dashboard-button" href="/dashboard/new"><SiteIcon name="plus" /> New event</Link>
        </section>
        {error && <p className="notice error" role="alert">{error}</p>}
        <div className="dashboard-filters" role="group" aria-label="Filter events by status">
          {(["active", "archived"] as const).map(view => (
            <button key={view} type="button" className="btn dashboard-button capitalize"
              aria-pressed={eventView === view} onClick={() => setEventView(view)}>
              <SiteIcon name={view === "active" ? "folder" : "archive"} /> {view}
            </button>
          ))}
        </div>
        {events.length ? (
          <ul className="dashboard-events">
            {events.map(event => {
              const status = eventStatus(event);
              return (
                <li key={event.id}>
                  <Link className="dashboard-event" href={organizerEventPath(event.slug)}>
                    <div className="dashboard-event-top">
                      <span className="dashboard-icon"><SiteIcon name={event.status === "archived" ? "archive" : "folder"} /></span>
                      <span className={`dashboard-event-status ${status.className}`}>{status.label}</span>
                    </div>
                    <h2>{event.name}</h2>
                    <span className="dashboard-event-action">Open event <SiteIcon name="arrow" /></span>
                  </Link>
                </li>
              );
            })}
          </ul>
        ) : (
          <section className="panel dashboard-state dashboard-empty">
            <span className="dashboard-icon"><SiteIcon name={eventView === "active" ? "folder" : "archive"} /></span>
            <div>
              <h2>{eventView === "active" ? "No events yet" : "No archived events"}</h2>
              {eventView === "active" && <p className="muted">Create an event using a Google Drive folder link.</p>}
            </div>
          </section>
        )}
      </main>
    </JhalakPage>
  );
}
