"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { GoogleMark, JhalakHeader, SignInButton } from "@/components/jhalak-ui";
import { LandingActionLabel } from "@/components/landing-action-label";
import { SiteIcon } from "@/components/site-icon";
import type { SiteUser } from "@/lib/site-user";
import "./landing-actions.css";

export default function VideoLanding({ user }: { user: SiteUser | null }) {
  const [motionAllowed, setMotionAllowed] = useState(false);

  useEffect(() => {
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const updatePreference = () => setMotionAllowed(!reducedMotion.matches);
    updatePreference();
    reducedMotion.addEventListener("change", updatePreference);
    return () => reducedMotion.removeEventListener("change", updatePreference);
  }, []);

  return (
    <div className="jhalak-ui jhalak-landing landing">
      <div className="landing-header"><JhalakHeader user={user} target="/" landing /></div>
      <main className="landing-stage">
        {motionAllowed && (
          <div className="landing-media" aria-hidden="true">
            <video src="/jhalak/landing-background.mp4" autoPlay muted loop playsInline />
          </div>
        )}
        <div className="landing-copy">
          <div className="landing-intro">
            <h1 className="landing-title">
              <span><span>Selfie. Search.</span></span>{" "}<span><span>Smile.</span></span>
            </h1>
            <p className="landing-tagline">Finds every photo you’re in, from one selfie</p>
          </div>
          <div className="l-ctas">
            <div className="l-btns">
              {user ? <Link href="/me/myphotos" className="l-btn primary"><SiteIcon name="photos" /><LandingActionLabel>My photos</LandingActionLabel></Link> : (
                <SignInButton className="l-btn primary l-google-signin" target="/">
                  <GoogleMark />
                  <LandingActionLabel className="lbl-long">Continue with Google</LandingActionLabel>
                  <LandingActionLabel className="lbl-short">Sign in</LandingActionLabel>
                </SignInButton>
              )}
              {user?.organizer && <Link href="/dashboard" className="l-btn ghost"><SiteIcon name="folder" /><LandingActionLabel>Organize</LandingActionLabel></Link>}
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
