import { createClient } from "@/lib/supabase/server";
import { getAccess } from "@/lib/api";
import { cache } from "react";

async function getPermissions(token: string | undefined) {
  if (token) {
    try { return await getAccess(token); } catch {}
  }
  return { admin: false, organizer: false };
}

export const getSiteUser = cache(async function () {
  if (process.env.NEXT_PUBLIC_LOCAL_DEV_AUTH === "true") {
    const access = await getPermissions(process.env.NEXT_PUBLIC_LOCAL_DEV_AUTH_TOKEN);
    return { id: "00000000-0000-4000-8000-000000000001", email: "developer@localhost", name: "Developer", customName: true, onboarded: true, ...access };
  }

  const supabase = await createClient();
  const { data } = await supabase.auth.getClaims();
  const claims = data?.claims;
  if (!claims?.sub) return null;

  const { data: { session } } = await supabase.auth.getSession();
  const access = await getPermissions(session?.access_token);
  const metadata = claims.user_metadata ?? {};
  const email = typeof claims.email === "string" ? claims.email : "";
  const name = metadata.jhalak_name ?? metadata.full_name;
  return {
    id: claims.sub, email, name: typeof name === "string" ? name : email || "Guest",
    customName: typeof metadata.jhalak_name === "string" && Boolean(metadata.jhalak_name.trim()),
    onboarded: metadata.jhalak_onboarded === true, ...access,
  };
});

export type SiteUser = NonNullable<Awaited<ReturnType<typeof getSiteUser>>>;
