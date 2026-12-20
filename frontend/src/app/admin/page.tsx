import type { Metadata } from "next";
import { JhalakPage, SignIn } from "@/components/jhalak-ui";
import OrganizerAccessForm from "@/components/organizer-access-form";
import { SiteIcon } from "@/components/site-icon";
import { getSiteUser } from "@/lib/site-user";
import "../dashboard/dashboard.css";
import "./admin.css";

export const metadata: Metadata = { title: "Admin" };

export default async function AdminPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const [user, { error }] = await Promise.all([getSiteUser(), searchParams]);
  return (
    <JhalakPage user={user} target="/admin">
      {!user ? (
        <main className="panel dashboard-state admin-gate">
          <div className="admin-heading"><span className="dashboard-icon"><SiteIcon name="shield" /></span><h1>Sign in to continue</h1></div>
          <SignIn target="/admin" failed={error === "auth_failed"} />
        </main>
      ) : user.admin ? (
        <main className="organizer-dashboard admin-access">
          <section className="dashboard-banner">
            <div className="dashboard-heading">
              <span className="dashboard-icon"><SiteIcon name="shield" /></span>
              <div>
                <h1>Organizer access</h1>
                <p className="muted">Choose who can create and manage events.</p>
              </div>
            </div>
          </section>
          <OrganizerAccessForm adminEmail={user.email} />
        </main>
      ) : (
        <main className="panel dashboard-state admin-gate">
          <div className="admin-heading"><span className="dashboard-icon"><SiteIcon name="shield" /></span><h1>Administrator access required</h1></div>
          <p className="muted">You’re signed in as {user.email}.</p>
        </main>
      )}
    </JhalakPage>
  );
}
