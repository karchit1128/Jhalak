"use client";

import Image from "next/image";
import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";
import { GoogleMark, JhalakHeader, SignInButton } from "@/components/jhalak-ui";
import { SITE_NAME } from "@/lib/site-brand";
import EventLinkForm from "@/components/event-link-form";
import { LandingActionLabel } from "@/components/landing-action-label";
import { SiteIcon } from "@/components/site-icon";
import type { SiteUser } from "@/lib/site-user";
import "./landing-actions.css";

const photos = [
  "codered-team-selfie", "codered-workstations", "codered-group", "codered-team-shirts", "codered-mentoring",
  "codered-team-session", "codered-audience", "codered-event-display", "codered-hardware", "codered-on-stage",
];

const goldenAngle = Math.PI * (3 - Math.sqrt(5));
const fullTurn = 2 * Math.PI;
const cameraDistance = 7.4 / 5;
const halfFieldOfView = 25 * Math.PI / 180;
const panelWidth = 1.5 / 5;
const degreesPerRadian = 180 / Math.PI;
const sphere = photos.map((_, index) => {
  const y = 1 - (2 * index) / (photos.length - 1);
  const latitudeRadius = Math.sqrt(1 - y * y);
  const longitude = index * goldenAngle;
  return { x: Math.cos(longitude) * latitudeRadius, y, z: Math.sin(longitude) * latitudeRadius };
});

export default function OrbitLanding({ user }: { user: SiteUser | null }) {
  const [linkOpen, setLinkOpen] = useState(false);
  const linkPanelId = useId();
  const linkToggle = useRef<HTMLButtonElement>(null);
  const space = useRef<HTMLDivElement>(null);
  const copy = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!space.current || !copy.current) return;
    const container = space.current;
    const content = copy.current;
    const sceneStyle = container.querySelector<HTMLDivElement>(".orbit-center")?.style;
    const heading = content.querySelector<HTMLElement>(".orbit-title");
    const tagline = content.querySelector<HTMLElement>(".orbit-sub");
    if (!sceneStyle || !heading || !tagline) return;
    const projectionStyle = sceneStyle;
    const title = heading;
    const subtitle = tagline;
    const elements = Array.from(container.querySelectorAll<HTMLDivElement>(".orbit-tile"));
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let geometry: ReturnType<typeof measure>;
    const camera = { yaw: 0, pitch: 0, targetYaw: 0, targetPitch: 0 };
    let elapsedSeconds = 0;
    let lastFrame = 0;
    let frame = 0;

    function moveCamera(event: PointerEvent) {
      if (event.pointerType !== "mouse" || reducedMotion.matches) return;
      camera.targetYaw = (event.clientX / window.innerWidth - 0.5) * 0.20;
      camera.targetPitch = (0.5 - event.clientY / window.innerHeight) * 0.10;
    }

    function measure() {
      const { width, height, left, top } = container.getBoundingClientRect();
      const phone = width <= 640;
      const focalLength = Math.min(height / (2 * Math.tan(halfFieldOfView)), width * (phone ? 0.94 : 0.88));
      const centerX = width / 2;
      const textBottom = subtitle.offsetTop + subtitle.offsetHeight;
      const centerY = content.offsetTop + (title.offsetTop + textBottom) / 2;
      const pixelsPerUnit = focalLength / cameraDistance;
      const size = panelWidth * pixelsPerUnit;
      projectionStyle.perspective = `${focalLength}px`;
      projectionStyle.perspectiveOrigin = `${centerX}px ${centerY}px`;
      projectionStyle.setProperty("--orbit-card-width", `${size}px`);
      const avoid = Array.from(content.querySelectorAll(".orbit-title > span, .orbit-sub, .l-btn, .l-link-field"), item => {
        const bounds = item.getBoundingClientRect();
        return {
          x: bounds.left + bounds.width / 2 - left,
          y: bounds.top + bounds.height / 2 - top,
          halfWidth: bounds.width / 2 + 14,
          halfHeight: bounds.height / 2 + 14,
        };
      });
      return { pixelsPerUnit, centerX, centerY, size, avoid };
    }

    function paint(elapsed: number) {
      const { pixelsPerUnit, centerX, centerY, size, avoid } = geometry;
      if (pixelsPerUnit === 0) return;
      elapsedSeconds += elapsed / 1000;
      const smoothing = 1 - Math.exp(-elapsed / 180);
      camera.yaw += (camera.targetYaw - camera.yaw) * smoothing;
      camera.pitch += (camera.targetPitch - camera.pitch) * smoothing;
      // A clock advances the globe on its vertical axis without moving the page.
      const rotation = (0.8 + elapsedSeconds * 0.18) % fullTurn - camera.yaw;
      const cos = Math.cos(rotation);
      const sin = Math.sin(rotation);
      const pitchCos = Math.cos(camera.pitch);
      const pitchSin = Math.sin(camera.pitch);
      sphere.forEach((point, index) => {
        const side = point.x * cos + point.z * sin;
        const rotatedZ = point.z * cos - point.x * sin;
        const drift = Math.sin(elapsedSeconds * 0.5 + index * 2.4);
        const up = (point.y + drift * 0.016) * pitchCos - rotatedZ * pitchSin;
        const depth = point.y * pitchSin + rotatedZ * pitchCos;
        const distanceToCamera = cameraDistance - depth;
        const scale = cameraDistance / distanceToCamera;
        const x = centerX + side * pixelsPerUnit * scale;
        const y = centerY - up * pixelsPerUnit * scale;
        let distance = Infinity;
        for (const box of avoid) {
          distance = Math.min(distance, Math.max(Math.abs(x - box.x) - box.halfWidth, Math.abs(y - box.y) - box.halfHeight));
        }
        const clearance = Math.min(1, Math.max(0, distance / (size * scale * 0.8)));
        const opacity = (0.96 - Math.max(0, distanceToCamera - 1.6) * 0.3) * (0.14 + clearance * 0.86);
        // Point the front of each photo toward the perspective camera.
        const yaw = Math.atan2(-side, distanceToCamera) * degreesPerRadian;
        const pitch = Math.atan2(-up, Math.hypot(side, distanceToCamera)) * degreesPerRadian;
        const element = elements[index];
        element.style.opacity = opacity.toFixed(3);
        const position = [centerX + side * pixelsPerUnit, centerY - up * pixelsPerUnit, depth * pixelsPerUnit];
        element.style.transform = `translate3d(${position.map(value => `${value.toFixed(2)}px`).join(", ")}) translate(-50%, -50%) rotateY(${yaw.toFixed(2)}deg) rotateX(${pitch.toFixed(2)}deg) rotateZ(${(drift * 1.1).toFixed(2)}deg)`;
      });
    }

    function animate(time: number) {
      if (reducedMotion.matches || document.hidden) return;
      if (time - lastFrame >= 1000 / 30) {
        paint(lastFrame ? Math.min(time - lastFrame, 50) : 0);
        lastFrame = time;
      }
      frame = requestAnimationFrame(animate);
    }

    function updateLayout() {
      cancelAnimationFrame(frame);
      lastFrame = 0;
      if (reducedMotion.matches) {
        camera.yaw = camera.pitch = camera.targetYaw = camera.targetPitch = 0;
      }
      geometry = measure();
      paint(0);
      if (!reducedMotion.matches && !document.hidden) frame = requestAnimationFrame(animate);
    }

    const resize = new ResizeObserver(updateLayout);
    resize.observe(container);
    resize.observe(content);
    const contentChanges = new MutationObserver(updateLayout);
    contentChanges.observe(content, { childList: true, subtree: true });
    reducedMotion.addEventListener("change", updateLayout);
    document.addEventListener("visibilitychange", updateLayout);
    window.addEventListener("pointermove", moveCamera);

    updateLayout();
    return () => {
      cancelAnimationFrame(frame);
      resize.disconnect();
      contentChanges.disconnect();
      reducedMotion.removeEventListener("change", updateLayout);
      document.removeEventListener("visibilitychange", updateLayout);
      window.removeEventListener("pointermove", moveCamera);
    };
  }, []);

  return (
    <div className="jhalak-ui jhalak-landing">
      <div className="landing v-orbit">
        <div className="l-wrap"><JhalakHeader user={user} target="/" landing /></div>
        <main className="orbit-stage">
          <div className="orbit-space" ref={space} aria-hidden="true">
            <div className="orbit-glow" />
            <div className="orbit-center">
              {photos.map(photo => (
                <div className="orbit-tile" key={photo}>
                  <div className="orbit-pop">
                    <Image src={"/jhalak/orbit/" + photo + ".webp"} alt="" fill unoptimized loading="eager" fetchPriority="low" draggable={false} />
                  </div>
                </div>
              ))}
            </div>
            <div className="orbit-vignette" />
          </div>
          <div className="orbit-copy" ref={copy}>
            <h1 className="orbit-title">
              <span><span>Selfie. Search.</span></span>{" "}<span><span>Smile.</span></span>
            </h1>
            <p className="orbit-sub">{SITE_NAME} finds every photo you’re in, from one selfie.</p>
            <div className="l-ctas" onKeyDown={event => {
              if (event.key === "Escape" && linkOpen) {
                setLinkOpen(false);
                linkToggle.current?.focus();
              }
            }}>
              <div className="l-btns">
                {user ? <Link href="/me/myphotos" className="l-btn primary"><SiteIcon name="photos" /><LandingActionLabel>My photos</LandingActionLabel></Link> : (
                  <SignInButton className="l-btn primary" target="/">
                    <GoogleMark />
                    <LandingActionLabel className="lbl-long">Continue with Google</LandingActionLabel>
                    <LandingActionLabel className="lbl-short">Sign in</LandingActionLabel>
                  </SignInButton>
                )}
                {user?.organizer && <Link href="/dashboard" className="l-btn ghost"><SiteIcon name="folder" /><LandingActionLabel>Organize</LandingActionLabel></Link>}
                <button ref={linkToggle} type="button" className="l-btn ghost" aria-expanded={linkOpen} aria-controls={linkPanelId}
                  onClick={() => setLinkOpen(open => !open)}>
                  <SiteIcon name="link" />
                  <LandingActionLabel className="lbl-long">Have an event link?</LandingActionLabel>
                  <LandingActionLabel className="lbl-short">Event link</LandingActionLabel>
                </button>
              </div>
              <div id={linkPanelId} className="l-link-panel" hidden={!linkOpen}>
                {linkOpen && <EventLinkForm inline />}
              </div>
            </div>
          </div>
        </main>
      </div>
    </div>
  );
}
