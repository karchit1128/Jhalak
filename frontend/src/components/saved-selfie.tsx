"use client";

import Image from "next/image";
import { useEffect, useId, useState } from "react";
import { SiteIcon } from "@/components/site-icon";
import { browserSelfie } from "@/lib/test-selfie";

export function SavedSelfie({ userId, onSaved, inLibrary = false }: {
  userId: string;
  onSaved?: () => Promise<void>;
  inLibrary?: boolean;
}) {
  const key = "guest:" + userId;
  const headingId = useId();
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(true);

  useEffect(() => {
    let active = true;
    void browserSelfie(key, "load").then(saved => {
      if (active) setFile(saved);
    }).catch(() => {
      if (active) setMessage("This browser couldn’t load a saved selfie.");
    }).finally(() => {
      if (active) setBusy(false);
    });
    return () => { active = false; };
  }, [key]);

  useEffect(() => {
    if (!file || !inLibrary) {
      setPreview("");
      return;
    }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file, inLibrary]);

  async function changeSelfie(nextFile: File | null) {
    setMessage("");
    if (nextFile && (!["image/jpeg", "image/png", "image/webp"].includes(nextFile.type) ||
      nextFile.size > 8 * 1024 * 1024 || nextFile.size === 0)) {
      setMessage("Choose a JPEG, PNG, or WebP image up to 8 MB.");
      return;
    }
    setBusy(true);
    try {
      await browserSelfie(key, nextFile ? "save" : "remove", nextFile ?? undefined);
      setFile(nextFile);
      setMessage(nextFile ? "Selfie saved on this device." : "Saved selfie removed.");
    } catch {
      setMessage("This browser couldn’t update your saved selfie.");
      return;
    } finally {
      setBusy(false);
    }
    if (nextFile && onSaved) await finishSetup();
  }

  async function finishSetup() {
    setBusy(true);
    try {
      await onSaved?.();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Couldn’t finish setup. Try again.");
    } finally {
      setBusy(false);
    }
  }

  const description = file ? file.name : "Save a selfie on this device so it’s ready when you search an event.";

  return (
    <section className={inLibrary ? "panel photo-panel photo-selfie" : "panel"} aria-labelledby={headingId}>
      {inLibrary ? (
        <div className="photo-panel-heading">
          <span className="photo-selfie-preview">
            {file && preview ? <Image src={preview} alt="" width={56} height={56} unoptimized /> : <SiteIcon name="camera" />}
          </span>
          <div>
            <h2 id={headingId}>Your saved selfie</h2>
            <p className="muted">{busy && !file && !message ? "Loading selfie…" : description}</p>
          </div>
        </div>
      ) : (
        <>
          <h2 id={headingId}>{file ? "Your saved selfie" : "Add a selfie"}</h2>
          <p className="muted">{description}</p>
        </>
      )}
      <div className={inLibrary ? "row photo-selfie-actions" : "row"}>
        <label className={inLibrary ? "btn primary photo-btn photo-file-btn" : "btn primary"}>
          {inLibrary && <SiteIcon name="upload" />}
          {file ? "Replace selfie" : "Add a selfie"}
          <input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" disabled={busy}
            onChange={e => {
              const nextFile = e.currentTarget.files?.[0];
              e.currentTarget.value = "";
              if (nextFile) void changeSelfie(nextFile);
            }} />
        </label>
        {file && (
          <button type="button" className={inLibrary ? "btn ghost photo-btn photo-remove-btn" : "btn ghost"} disabled={busy} onClick={() => changeSelfie(null)}>
            {inLibrary && <SiteIcon name="trash" />}
            {inLibrary ? "Remove selfie" : "Remove saved selfie"}
          </button>
        )}
        {file && onSaved && <button type="button" className="btn primary" disabled={busy} onClick={finishSetup}>Finish setup</button>}
      </div>
      {message && <p role="status" className="muted small">{message}</p>}
    </section>
  );
}
