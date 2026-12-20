import OrbitLanding from "@/components/orbit-landing";
import { getSiteUser } from "@/lib/site-user";
import { redirect } from "next/navigation";

export default async function Home() {
  const user = await getSiteUser();
  if (user && !user.onboarded) redirect("/welcome");
  return <OrbitLanding user={user} />;
}
