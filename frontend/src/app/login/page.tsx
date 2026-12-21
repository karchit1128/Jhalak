import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { JhalakPage, SignIn } from "@/components/jhalak-ui";
import { guestSignInReturnPath } from "@/lib/guest-event-path";
import { getSiteUser } from "@/lib/site-user";

export const metadata: Metadata = { title: "Sign in" };

export default async function LoginPage({ searchParams }: {
  searchParams: Promise<{ next?: string; error?: string }>;
}) {
  const [user, { next, error }] = await Promise.all([getSiteUser(), searchParams]);
  const target = guestSignInReturnPath(next) ?? "/me/myphotos";
  if (user || target !== "/me/myphotos") redirect(target);

  return (
    <JhalakPage user={null} target={target}>
      <main className="panel">
        <h1>Sign in to see your saved photos</h1>
        <SignIn target={target} failed={error === "auth_failed"} />
      </main>
    </JhalakPage>
  );
}
