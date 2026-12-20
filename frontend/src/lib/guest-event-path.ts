export function validEventSlug(value: unknown): boolean {
  return typeof value === "string" && /^[\p{L}\p{N}_-]{1,100}$/u.test(value);
}

export function guestPhotosPath(slug: string) {
  return "/me/myphotos?event=" + encodeURIComponent(slug);
}

export function guestEventPath(slug: string) {
  return "/me/myphotos/" + encodeURIComponent(slug);
}

export function organizerEventPath(slug: string): string {
  return slug === "new" ? "/dashboard/new?manage=1" : "/dashboard/" + encodeURIComponent(slug);
}

export function signInReturnPath(value: unknown): string | null {
  if (value === "/" || value === "/welcome" || value === "/admin" || value === "/dashboard" || value === "/dashboard/new?manage=1") return value;
  if (value === "/me" || value === "/me/myphotos") return "/me/myphotos";
  if (typeof value === "string" && (value.startsWith("/me?event=") || value.startsWith("/me/myphotos?event="))) {
    try {
      const slug = decodeURIComponent(value.slice(value.indexOf("=") + 1));
      return validEventSlug(slug) ? guestEventPath(slug) : null;
    } catch {
      return null;
    }
  }
  if (typeof value === "string" && value.startsWith("/me/myphotos/")) {
    try {
      const slug = decodeURIComponent(value.slice("/me/myphotos/".length));
      return validEventSlug(slug) ? guestEventPath(slug) : null;
    } catch {
      return null;
    }
  }
  if (typeof value !== "string" || !value.startsWith("/dashboard/")) return null;
  try {
    const slug = decodeURIComponent(value.slice("/dashboard/".length));
    return /^[\p{L}\p{N}_-]{1,100}$/u.test(slug) ? `/dashboard/${encodeURIComponent(slug)}` : null;
  } catch {
    return null;
  }
}

export function guestSignInReturnPath(value: unknown) {
  const target = signInReturnPath(value);
  return target && (target === "/me/myphotos" || target.startsWith("/me/myphotos/")) ? target : null;
}

export function guestLoginPath(target: string) {
  return "/login?" + new URLSearchParams({ next: target }).toString();
}
