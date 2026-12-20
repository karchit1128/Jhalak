"use client";

import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { SiteIcon } from "@/components/site-icon";
import { LandingActionLabel } from "@/components/landing-action-label";
import { guestEventPath, validEventSlug } from "@/lib/guest-event-path";

export default function EventLinkForm({ inline = false }: { inline?: boolean }) {
  const router = useRouter();
  const [value, setValue] = useState("");
  const [error, setError] = useState("");
  const inputId = useId();
  const errorId = useId();
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (inline) field.current?.focus();
  }, [inline]);

  function openEvent(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    const input = value.trim();
    let slug: string | null = input;
    if (!validEventSlug(input)) {
      try {
        const url = new URL(input.startsWith("/") || input.includes("://") ? input : "https://" + input, window.location.origin);
        const path = url.pathname.replace(/\/$/, "");
        const legacy = /^\/(?:e|event)\/([^/]+)$/.exec(path);
        const detail = /^\/me\/myphotos\/([^/]+)$/.exec(path);
        const slugInPath = (legacy ?? detail)?.[1];
        slug = path === "/me" || path === "/me/myphotos" ? url.searchParams.get("event")
          : slugInPath ? decodeURIComponent(slugInPath) : null;
      } catch {
        slug = null;
      }
    }
    if (!slug || !validEventSlug(slug)) {
      setError("Paste an event link or enter the event code.");
      return;
    }
    router.push(guestEventPath(slug));
  }

  if (inline) {
    return (
      <form className="l-link" onSubmit={openEvent}>
        <label className="l-link-field">
          <SiteIcon name="link" />
          <span className="sr-only">Event link</span>
          <input ref={field} value={value} onChange={e => { setValue(e.target.value); setError(""); }}
            placeholder="Paste a link or event code" autoCapitalize="none" spellCheck={false}
            aria-invalid={Boolean(error)} aria-describedby={error ? errorId : undefined} required />
        </label>
        <button type="submit" className="l-btn primary"><LandingActionLabel>Open</LandingActionLabel><SiteIcon name="arrow" /></button>
        {error && <p id={errorId} className="l-link-error" role="alert">{error}</p>}
      </form>
    );
  }

  return (
    <form className="panel photo-panel photo-link-form" onSubmit={openEvent}>
      <div className="photo-panel-heading">
        <span className="photo-icon"><SiteIcon name="link" /></span>
        <h2><label htmlFor={inputId}>Event link</label></h2>
      </div>
      <div className="photo-link-controls">
        <input id={inputId} value={value} onChange={e => { setValue(e.target.value); setError(""); }}
          placeholder="Paste a link or event code" autoCapitalize="none" spellCheck={false}
          aria-invalid={Boolean(error)} aria-describedby={error ? errorId : undefined} required />
        <button type="submit" className="btn primary photo-btn">Open event <SiteIcon name="arrow" /></button>
      </div>
      {error && <p id={errorId} className="error small" role="alert">{error}</p>}
    </form>
  );
}
