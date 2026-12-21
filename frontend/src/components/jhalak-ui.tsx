"use client";

import Image from "next/image";
import Link from "next/link";
import { SITE_NAME } from "@/lib/site-brand";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ComponentProps, type ReactNode } from "react";
import { SiteIcon } from "@/components/site-icon";
import { googleSignIn } from "@/lib/google-sign-in";
import { clearGuestPhotos } from "@/lib/guest-activity";
import { createClient } from "@/lib/supabase/client";

export function GoogleMark() {
  return (
    <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
      <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C37 6.1 30.8 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
      <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.3 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
    </svg>
  );
}

export function SignInButton({ target, className, children, driveAccess }: {
  target: string;
  className?: string;
  children: ReactNode;
  driveAccess?: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function signIn() {
    setBusy(true);
    setError("");
    try {
      await googleSignIn(target, driveAccess);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t open Google sign-in.");
      setBusy(false);
    }
  }

  return (
    <>
      <button type="button" className={className ?? "btn primary"} onClick={signIn} disabled={busy}>
        {busy ? "Opening Google…" : children}
      </button>
      {error && <p className="error small" role="alert">{error}</p>}
    </>
  );
}

export function SignIn({ target, failed, driveAccess }: { target: string; failed?: boolean; driveAccess?: boolean }) {
  return (
    <div className="signin">
      <SignInButton target={target} driveAccess={driveAccess}><GoogleMark /> Continue with Google</SignInButton>
      {failed && <p role="alert" className="error small">Google sign-in didn’t finish. Try again.</p>}
    </div>
  );
}

type Theme = "auto" | "light" | "dark";
const themeChoices = { auto: "light", light: "dark", dark: "auto" } as const;

function ThemeSwitch() {
  const [theme, setTheme] = useState<Theme>("auto");

  useEffect(() => {
    const value = document.documentElement.dataset.theme;
    if (value === "light" || value === "dark") setTheme(value);
  }, []);

  function cycleTheme() {
    const next = themeChoices[theme];
    setTheme(next);
    if (next === "auto") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = next;
    try { localStorage.setItem("jhalak-theme", next); } catch {}
  }

  return (
    <button type="button" className="btn small ghost nav-button theme-switch" onClick={cycleTheme}
      aria-label={`Change color theme, current theme ${theme}`} title={`Theme: ${theme}`}>
      <SiteIcon name={theme} />
      <span className="capitalize">{theme}</span>
    </button>
  );
}

export function JhalakHeader({ user, target = "/me", landing = false, publicEvent = false }: {
  user?: { name: string; id?: string; organizer?: boolean; admin?: boolean } | null;
  target?: string;
  landing?: boolean;
  publicEvent?: boolean;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const name = user?.name;

  function accountLink(href: string, label: string, icon: ComponentProps<typeof SiteIcon>["name"]) {
    const current = pathname === href;
    const inSection = current || pathname?.startsWith(href + "/");
    return (
      <Link href={href} className="btn small ghost nav-button" aria-current={current ? "page" : inSection ? "location" : undefined}
        onClick={event => event.currentTarget.closest("details")?.removeAttribute("open")}>
        <SiteIcon name={icon} />
        {label}
      </Link>
    );
  }

  const accountLinks = user && (
    <>
      {accountLink("/me/myphotos", "My photos", "photos")}
      {user.organizer && accountLink("/dashboard", "Organize", "folder")}
      {user.admin && accountLink("/admin", "Admin", "shield")}
    </>
  );

  async function signOut() {
    await createClient().auth.signOut();
    if (user?.id) clearGuestPhotos(user.id);
    router.push("/");
    router.refresh();
  }

  return (
    <header className="topbar">
      <Link href="/" className="wordmark" aria-label={`${SITE_NAME} home`}>
        <Image src="/jhalak/ecell-logo.png" alt="E-Cell BMSIT&M" width={52} height={53} loading="eager" />
      </Link>
      {!landing && <ThemeSwitch />}
      {user ? (
        <>
          <nav className="user" aria-label="Account">
            {accountLinks}
            <span className="nav-name-card" title={name}>
              <SiteIcon name="user" />
              <span>{name}</span>
            </span>
            <button className="btn small ghost nav-button" type="button" onClick={signOut}>
              <SiteIcon name="signOut" /> Sign out
            </button>
          </nav>
          <details className="phone-menu">
            <summary className="pm-trigger nav-button" aria-label="Account menu">
              {name?.slice(0, 1).toUpperCase()}
            </summary>
            <nav className="pm-sheet" aria-label="Account">
              <span className="pm-name">{name}</span>
              {accountLinks}
              <button type="button" className="btn small ghost nav-button" onClick={signOut}><SiteIcon name="signOut" /> Sign out</button>
            </nav>
          </details>
        </>
      ) : !publicEvent && (
        <SignInButton target={target} className="btn small nav-button" driveAccess={target.startsWith("/dashboard")}>
          <SiteIcon name="signIn" /> Sign in
        </SignInButton>
      )}
    </header>
  );
}

export function JhalakPage({ children, user, target, publicEvent }: {
  children: ReactNode;
  user?: { name: string; id?: string; organizer?: boolean; admin?: boolean } | null;
  target?: string;
  publicEvent?: boolean;
}) {
  return (
    <div className="jhalak-ui">
      <div className="page">
        <JhalakHeader user={user} target={target} publicEvent={publicEvent} />
        {children}
      </div>
    </div>
  );
}
