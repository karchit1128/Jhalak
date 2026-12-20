import { redirect } from "next/navigation";
import { guestEventPath, validEventSlug } from "@/lib/guest-event-path";

export default async function MeAlias({ searchParams }: { searchParams: Promise<{ event?: string }> }) {
  const { event } = await searchParams;
  redirect(event && validEventSlug(event) ? guestEventPath(event) : "/me/myphotos");
}
