import VideoLanding from "@/components/video-landing";
import { getSiteUser } from "@/lib/site-user";
import { redirect } from "next/navigation";

export default async function Home() {
  const user = await getSiteUser();
  if (user && !user.onboarded) redirect("/welcome");
  return <VideoLanding user={user} />;
}
