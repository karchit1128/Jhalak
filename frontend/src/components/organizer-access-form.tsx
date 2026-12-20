"use client";

import { useEffect, useState, type FormEvent } from "react";
import { SiteIcon } from "@/components/site-icon";
import { grantOrganizer, listOrganizers, revokeOrganizer } from "@/lib/api";
import { createClient } from "@/lib/supabase/client";

async function accessToken() {
  const { data: { session } } = await createClient().auth.getSession();
  if (!session) throw new Error("Sign in again to manage organizer access.");
  return session.access_token;
}

export default function OrganizerAccessForm({ adminEmail }: { adminEmail: string }) {
  const [emails, setEmails] = useState<string[] | null>(null);
  const [email, setEmail] = useState("");
  const [pending, setPending] = useState<{ address: string; revoke: boolean } | null>(null);
  const [issue, setIssue] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;
    void accessToken().then(listOrganizers).then(result => {
      if (active) setEmails(result);
    }).catch(err => {
      if (active) setIssue(err instanceof Error ? err.message : "Couldn’t load organizer access.");
    });
    return () => { active = false; };
  }, []);

  async function update(address: string, revoke = false) {
    if (pending) return;
    setPending({ address, revoke });
    setIssue("");
    setNotice("");
    try {
      const token = await accessToken();
      if (revoke) {
        await revokeOrganizer(token, address);
        setEmails(current => current?.filter(email => email !== address) ?? null);
        setNotice("Organizer access removed for " + address + ".");
        return;
      }
      await grantOrganizer(token, address);
      setEmail("");
      setEmails(await listOrganizers(token));
      setNotice("Organizer access granted to " + address + ".");
    } catch (err) {
      setIssue(err instanceof Error ? err.message : "Couldn’t update organizer access.");
    } finally {
      setPending(null);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void update(email.trim());
  }

  const organizers = emails?.filter(address => address.toLowerCase() !== adminEmail.toLowerCase());

  return (
    <>
      {issue && <p className="admin-feedback error" role="alert">{issue}</p>}
      {notice && <p className="admin-feedback" role="status"><SiteIcon name="check" />{notice}</p>}
      <div className="admin-access-grid">
        <form className="panel admin-panel" onSubmit={submit} aria-labelledby="admin-grant-title">
          <div className="admin-heading">
            <span className="dashboard-icon"><SiteIcon name="userPlus" /></span>
            <h2 id="admin-grant-title">Grant access</h2>
          </div>
          <label className="field">
            <span>Google email address</span>
            <input type="email" value={email} onChange={e => setEmail(e.target.value)} required maxLength={255}
              placeholder="name@example.com" autoCapitalize="none" autoComplete="off" />
          </label>
          <div className="row">
            <button type="submit" className="btn primary dashboard-button" disabled={Boolean(pending)}>
              <SiteIcon name="plus" /> {pending && !pending.revoke ? "Granting access…" : "Grant organizer access"}
            </button>
          </div>
        </form>
        <section className="panel admin-panel" aria-labelledby="admin-organizers-title">
          <div className="admin-heading">
            <span className="dashboard-icon"><SiteIcon name="user" /></span>
            <h2 id="admin-organizers-title">Who can organize</h2>
          </div>
          <ul className="admin-accounts">
            <li className="admin-account admin-account-owner">
              <span className="admin-account-address">{adminEmail}</span>
              <span className="admin-role">Admin</span>
            </li>
            {organizers?.map(address => (
              <li className="admin-account" key={address}>
                <span className="admin-account-address">{address}</span>
                <button type="button" className="btn dashboard-button admin-revoke"
                  aria-label={"Remove organizer access for " + address} disabled={Boolean(pending)} onClick={() => update(address, true)}>
                  <SiteIcon name="trash" /> {pending?.revoke && pending.address === address ? "Removing…" : "Remove access"}
                </button>
              </li>
            ))}
          </ul>
          {emails === null && !issue && <p className="muted" role="status">Loading organizer access…</p>}
          {organizers?.length === 0 && <p className="muted admin-empty">No additional organizers yet.</p>}
        </section>
      </div>
    </>
  );
}
