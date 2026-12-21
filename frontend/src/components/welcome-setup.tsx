"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { SavedSelfie } from "@/components/saved-selfie";
import { SITE_NAME } from "@/lib/site-brand";
import { createClient } from "@/lib/supabase/client";
import type { SiteUser } from "@/lib/site-user";

export default function WelcomeSetup({ user, target }: { user: SiteUser; target: string }) {
  const router = useRouter();
  const [name, setName] = useState(user.name);
  const [step, setStep] = useState(user.customName ? 2 : 1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function saveName(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    setError("");
    try {
      const { error } = await createClient().auth.updateUser({ data: { jhalak_name: name.trim() } });
      if (error) throw error;
      setStep(2);
    } catch {
      setError("Couldn’t save your name. Try again.");
    } finally {
      setBusy(false);
    }
  }

  async function finishSetup() {
    const { auth } = createClient();
    const { error } = await auth.updateUser({ data: { jhalak_onboarded: true } });
    if (error) throw new Error("Your selfie is saved. Try finishing setup again.");
    const { error: refreshError } = await auth.refreshSession();
    if (refreshError) throw new Error("Your setup is saved. Try continuing again.");
    router.replace(target);
    router.refresh();
  }

  return (
    <>
      <section className="hero">
        <span className="eyebrow">Welcome to {SITE_NAME} · step {step} of 2</span>
        <h1>{step === 1 ? "What should we call you?" : "Add your selfies, once."}</h1>
        <p className="lede">{step === 1 ? `Choose the name you’ll see in ${SITE_NAME}.` : "Your saved selfie is ready to use whenever you open an event on this device."}</p>
      </section>
      {step === 1 ? (
        <form className="panel" onSubmit={saveName}>
          <label className="field"><span>Your name</span><input value={name} onChange={e => setName(e.target.value)} autoComplete="name" required maxLength={80} /></label>
          <span className="muted small">Signed in as {user.email}</span>
          <div className="row"><button className="btn primary" type="submit" disabled={busy || !name.trim()}>Continue</button></div>
          {error && <p className="error" role="alert">{error}</p>}
        </form>
      ) : (
        <SavedSelfie userId={user.id} onSaved={finishSetup} />
      )}
    </>
  );
}
