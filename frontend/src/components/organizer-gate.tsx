import type { ReactNode } from "react";
import { JhalakPage, SignIn } from "@/components/jhalak-ui";
import { SITE_NAME } from "@/lib/site-brand";
import type { SiteUser } from "@/lib/site-user";

export function OrganizerGate({ user, target, failed, panelClassName = "", children }: {
  user: SiteUser | null;
  target: string;
  failed?: boolean;
  panelClassName?: string;
  children: ReactNode;
}) {
  if (user?.organizer) return children;
  return (
    <JhalakPage user={user} target={target}>
      <main className={`panel ${panelClassName}`}>
        <h2>{user ? "Organizer access required" : "Sign in to continue"}</h2>
        {user ? <p className="muted">Ask the {SITE_NAME} admin to grant access to {user.email}.</p> : (
          <SignIn target={target} driveAccess failed={failed} />
        )}
      </main>
    </JhalakPage>
  );
}
