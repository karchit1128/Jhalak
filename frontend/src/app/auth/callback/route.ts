import { NextRequest, NextResponse } from "next/server";
import { createClient } from "@/lib/supabase/server";
import { guestLoginPath, guestSignInReturnPath, signInReturnPath } from "@/lib/guest-event-path";
import { syncProfile } from "@/lib/api";

export async function GET(request: NextRequest) {
  const { searchParams, origin } = new URL(request.url);
  const code = searchParams.get("code");
  const returnTo = request.cookies.get("jhalak_guest_return")?.value ?? "";
  const guestTarget = guestSignInReturnPath(returnTo);
  const next = guestTarget ?? signInReturnPath(returnTo) ?? "/dashboard";
  const driveConnect = request.cookies.get("jhalak_drive_connect")?.value === "1" && next.startsWith("/dashboard");

  function finish(target: string, error?: string) {
    const url = new URL(target, origin);
    if (error) url.searchParams.set("error", error);
    const response = NextResponse.redirect(url);
    for (const cookie of ["jhalak_guest_return", "jhalak_drive_connect"]) {
      response.cookies.set(cookie, "", { path: "/auth/callback", maxAge: 0 });
    }
    return response;
  }

  if (code) {
    const supabase = await createClient();
    const { data: { session }, error } = await supabase.auth.exchangeCodeForSession(code);
    if (!error) {
      if (driveConnect && session) {
        if (!session.provider_token && !session.provider_refresh_token) return finish(next, "drive_failed");
        try {
          await syncProfile(session.access_token, {
            provider_token: session.provider_token ?? undefined,
            provider_refresh_token: session.provider_refresh_token ?? undefined,
          });
        } catch {
          return finish(next, "drive_failed");
        }
      }
      if (!guestTarget && session && session.user.user_metadata.jhalak_onboarded !== true) {
        return finish("/welcome?next=" + encodeURIComponent(next === "/welcome" ? "/" : next));
      }
      return finish(next);
    }
  }

  return finish(guestTarget ? guestLoginPath(guestTarget) : next, "auth_failed");
}
