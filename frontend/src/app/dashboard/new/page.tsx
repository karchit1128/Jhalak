import type { Metadata } from "next";
import AdminDashboard from "@/components/admin-dashboard";
import { OrganizerGate } from "@/components/organizer-gate";
import { getSiteUser } from "@/lib/site-user";
import "../dashboard.css";
import "../manage-event.css";
import "./new-event.css";

export const metadata: Metadata = { title: "New event" };

export default async function NewEventPage({ searchParams }: { searchParams: Promise<{ manage?: string; error?: string }> }) {
  const [user, { manage, error }] = await Promise.all([getSiteUser(), searchParams]);
  const target = manage === "1" ? "/dashboard/new?manage=1" : "/dashboard/new";
  return (
    <OrganizerGate user={user} target={target} failed={error === "auth_failed"} panelClassName="dashboard-state">
      {user && <AdminDashboard siteUser={user} organizer={manage === "1" ? { view: "event", slug: "new" } : { view: "new" }} />}
    </OrganizerGate>
  );
}
