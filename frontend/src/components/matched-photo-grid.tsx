"use client";

/* eslint-disable @next/next/no-img-element */
import { useEffect, useRef, useState, type MouseEvent } from "react";
import { SiteIcon } from "@/components/site-icon";
import type { GuestPhoto } from "@/lib/guest-activity";

const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api";

function photoUrl(slug: string, photo: GuestPhoto, action: "thumbnail" | "download") {
  return apiUrl + "/public/events/" + encodeURIComponent(slug) + "/photos/" + photo.id + "/" + action + "?token=" + encodeURIComponent(photo.access_token);
}

export default function MatchedPhotoGrid({ slug, photos }: { slug: string; photos: GuestPhoto[] }) {
  const [selecting, setSelecting] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());
  const [previewId, setPreviewId] = useState<string | null>(null);
  const [zoomed, setZoomed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const request = useRef<AbortController | null>(null);
  const selected = photos.filter(photo => selectedIds.has(photo.id));
  const preview = photos.find(photo => photo.id === previewId);

  useEffect(() => () => request.current?.abort(), []);

  useEffect(() => {
    if (previewId && !preview) dialog.current?.close();
  }, [previewId, preview]);

  function toggleSelection() {
    setSelecting(!selecting);
    setSelectedIds(new Set());
    setNotice("");
  }

  function togglePhoto(photoId: string, checked: boolean) {
    setSelectedIds(current => {
      const next = new Set(current);
      if (checked) next.add(photoId);
      else next.delete(photoId);
      return next;
    });
  }

  function openPreview(photo: GuestPhoto) {
    setPreviewId(photo.id);
    setZoomed(false);
    if (!dialog.current?.open) dialog.current?.showModal();
  }

  function closeOnBackdrop(event: MouseEvent<HTMLDialogElement>) {
    if (event.target === event.currentTarget) event.currentTarget.close();
  }

  async function downloadZip(items: GuestPhoto[], selectedOnly: boolean) {
    if (request.current || items.length === 0) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setNotice("");
    try {
      const response = await fetch(apiUrl + "/public/events/" + encodeURIComponent(slug) + "/download-zip", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ photos: items }),
        signal: controller.signal,
      });
      if (!response.ok) {
        const error = await response.json().catch(() => null) as { detail?: unknown } | null;
        throw new Error(typeof error?.detail === "string" ? error.detail : "Couldn’t download this ZIP.");
      }
      const zip = await response.blob();
      if (controller.signal.aborted) return;
      const url = URL.createObjectURL(zip);
      const link = document.createElement("a");
      link.href = url;
      link.download = slug + (selectedOnly ? "-selected-photos.zip" : "-photos.zip");
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 10000);
      setNotice("ZIP download started.");
    } catch (error) {
      if (!controller.signal.aborted) setNotice(error instanceof Error ? error.message : "Couldn’t download this ZIP.");
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return (
    <>
      <div className="row gallery-toolbar" role="group" aria-label="Photo download options">
        <button type="button" className="btn primary gallery-button" disabled={busy} onClick={() => downloadZip(photos, false)}>
          <SiteIcon name="download" /> Download all as ZIP
        </button>
        <button type="button" className="btn gallery-button" aria-pressed={selecting} onClick={toggleSelection}>
          <SiteIcon name={selecting ? "close" : "select"} />
          {selecting ? "Cancel selection" : "Select photos"}
        </button>
        {selecting && (
          <button type="button" className="btn gallery-button" disabled={busy || !selected.length} onClick={() => downloadZip(selected, true)}>
            <SiteIcon name="download" /> Download selected as ZIP ({selected.length})
          </button>
        )}
      </div>
      {(busy || notice) && <p className="gallery-feedback" role="status">{busy ? "Preparing your ZIP…" : notice}</p>}
      <div className="event-photo-grid">
        {photos.map((photo, index) => (
          <article key={photo.id} className="event-photo">
            <button type="button" className="event-photo-open" onClick={() => openPreview(photo)} aria-label={"Enlarge photo " + (index + 1)}>
              <img src={photoUrl(slug, photo, "thumbnail")} alt="Matched event photo" loading={index < 3 ? "eager" : "lazy"} decoding="async" />
              <span className="gallery-expand"><SiteIcon name="expand" /></span>
            </button>
            {selecting && (
              <label className="event-photo-selection">
                <input type="checkbox" checked={selectedIds.has(photo.id)}
                  onChange={event => togglePhoto(photo.id, event.currentTarget.checked)} aria-label={"Select photo " + (index + 1)} />
              </label>
            )}
          </article>
        ))}
      </div>
      <dialog ref={dialog} className="event-photo-dialog" aria-label="Enlarged event photo"
        onClose={() => setPreviewId(null)} onClick={closeOnBackdrop}>
        <div className="event-photo-preview">
          <div className="row gallery-preview-actions">
            <button type="button" className="btn gallery-button" onClick={() => dialog.current?.close()}><SiteIcon name="close" /> Close</button>
            <button type="button" className="btn gallery-button" aria-pressed={zoomed} onClick={() => setZoomed(value => !value)}>
              <SiteIcon name={zoomed ? "zoomOut" : "zoomIn"} />
              {zoomed ? "Fit to screen" : "Zoom in"}
            </button>
            {preview && <a className="btn gallery-button" href={photoUrl(slug, preview, "download")}><SiteIcon name="download" /> Download original</a>}
          </div>
          {preview && (
            <div className={zoomed ? "event-photo-full-size" : "event-photo-fit"}>
              <img key={preview.id} src={zoomed ? photoUrl(slug, preview, "download") + "&inline=true" : photoUrl(slug, preview, "thumbnail")}
                alt="Enlarged event photo" decoding="async" />
            </div>
          )}
        </div>
      </dialog>
    </>
  );
}
