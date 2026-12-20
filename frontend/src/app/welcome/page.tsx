import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { JhalakPage, SignIn } from "@/components/jhalak-ui";
import WelcomeSetup from "@/components/welcome-setup";
import { signInReturnPath } from "@/lib/guest-event-path";
import { getSiteUser } from "@/lib/site-user";

export const metadata: Metadata = { title: "Welcome" };

export default async function WelcomePage({ searchParams }: { searchParams: Promise<{ next?: string; error?: string }> }) {
  const [user, { next, error }] = await Promise.all([getSiteUser(), searchParams]);
  const returnPath = signInReturnPath(next);
  const target = returnPath && returnPath !== "/welcome" ? returnPath : "/";
  if (user?.onboarded) redirect(target);
  return (
    <JhalakPage user={user} target="/welcome">
      {user ? <WelcomeSetup user={user} target={target} /> : (
        <section className="panel"><h2>Sign in to get started</h2><SignIn target={target} failed={error === "auth_failed"} /></section>
      )}
    </JhalakPage>
  );
}
