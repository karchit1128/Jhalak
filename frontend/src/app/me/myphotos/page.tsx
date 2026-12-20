import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { JhalakPage, SignIn } from "@/components/jhalak-ui";
import MyEventFolders from "@/components/my-event-folders";
import { getSiteUser } from "@/lib/site-user";
import { guestEventPath, validEventSlug } from "@/lib/guest-event-path";
import "./my-photos.css";

export const metadata: Metadata = { title: "My photos" };

export default async function MyPhotosPage({ searchParams }: { searchParams: Promise<{ event?: string; error?: string }> }) {
  const { event, error } = await searchParams;
  if (event && validEventSlug(event)) redirect(guestEventPath(event));

  const user = await getSiteUser();
  const target = "/me/myphotos";

  return (
    <JhalakPage user={user} target={target}>
      <main className="my-photos">
        <section className="hero"><h1>My photos</h1></section>
        {user ? <MyEventFolders userId={user.id} /> : (
          <section className="panel photo-panel"><h2>Sign in to see your photos</h2><SignIn target={target} failed={error === "auth_failed"} /></section>
        )}
      </main>
    </JhalakPage>
  );
}
