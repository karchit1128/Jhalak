import type { Metadata } from "next";
import AdminDashboard from "@/components/admin-dashboard";
import { OrganizerGate } from "@/components/organizer-gate";
import { getSiteUser } from "@/lib/site-user";
import "./dashboard.css";

export const metadata: Metadata = { title: "Your events" };

export default async function DashboardPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const [user, { error }] = await Promise.all([getSiteUser(), searchParams]);
  return (
    <OrganizerGate user={user} target="/dashboard" failed={error === "auth_failed"} panelClassName="dashboard-state">
      {user && <AdminDashboard siteUser={user} />}
    </OrganizerGate>
  );
}
