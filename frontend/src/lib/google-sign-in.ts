import { createClient } from "@/lib/supabase/client";

export async function googleSignIn(target: string, driveAccess = false) {
  const secure = window.location.protocol === "https:" ? "; Secure" : "";
  document.cookie = `jhalak_guest_return=${encodeURIComponent(target)}; Path=/auth/callback; Max-Age=900; SameSite=Lax${secure}`;
  document.cookie = `jhalak_drive_connect=${driveAccess ? "1" : ""}; Path=/auth/callback; Max-Age=${driveAccess ? 900 : 0}; SameSite=Lax${secure}`;
  const supabase = createClient();
  const { error } = await supabase.auth.signInWithOAuth({
    provider: "google",
    options: {
      redirectTo: `${window.location.origin}/auth/callback?next=/admin`,
      scopes: driveAccess ? "https://www.googleapis.com/auth/drive.readonly email profile openid" : "openid email profile",
      queryParams: driveAccess ? { access_type: "offline", prompt: "consent" } : undefined,
    },
  });
  if (error) throw error;
}
