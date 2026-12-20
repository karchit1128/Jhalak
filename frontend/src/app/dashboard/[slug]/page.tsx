import type { Metadata } from "next";
import AdminDashboard from "@/components/admin-dashboard";
import { OrganizerGate } from "@/components/organizer-gate";
import { organizerEventPath } from "@/lib/guest-event-path";
import { getSiteUser } from "@/lib/site-user";
import "../dashboard.css";
import "../manage-event.css";

export const metadata: Metadata = { title: "Manage event" };

export default async function ManageEventPage({ params, searchParams }: {
  params: Promise<{ slug: string }>;
  searchParams: Promise<{ error?: string }>;
}) {
  const [user, { slug }, { error }] = await Promise.all([getSiteUser(), params, searchParams]);
  return (
    <OrganizerGate user={user} target={organizerEventPath(slug)} failed={error === "auth_failed"} panelClassName="dashboard-state">
      {user && <AdminDashboard key={slug} siteUser={user} organizer={{ view: "event", slug }} />}
    </OrganizerGate>
  );
}
