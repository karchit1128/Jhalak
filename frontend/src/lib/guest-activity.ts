type GuestEvent = { slug: string; name: string; matches: number };
export type GuestPhoto = { id: string; access_token: string };

const recentPhotos = new Map<string, Map<string, GuestPhoto[]>>();

export function savedGuestPhotoLinks(userId: string, slug: string) {
  return recentPhotos.get(userId)?.get(slug) ?? [];
}

export function currentGuestPhotos(userId: string, slug: string) {
  return savedGuestPhotoLinks(userId, slug).filter(photo => {
    try {
      const segment = photo.access_token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
      const { exp } = JSON.parse(atob(segment));
      return typeof exp === "number" && exp * 1000 > Date.now();
    } catch {
      return false;
    }
  });
}

export function recentGuestEvents(userId: string): GuestEvent[] {
  try {
    const raw = JSON.parse(sessionStorage.getItem("jhalak-events:" + userId) ?? "[]");
    if (Array.isArray(raw)) {
      return raw.filter((entry): entry is GuestEvent =>
        entry && typeof entry.slug === "string" && typeof entry.name === "string" && typeof entry.matches === "number"
      );
    }
  } catch {}
  return [];
}

export function recordGuestEvent(userId: string, event: GuestEvent, photos: GuestPhoto[]) {
  const byEvent = recentPhotos.get(userId) ?? new Map<string, GuestPhoto[]>();
  byEvent.set(event.slug, photos);
  recentPhotos.set(userId, byEvent);
  try {
    const events = recentGuestEvents(userId).filter(entry => entry.slug !== event.slug);
    sessionStorage.setItem("jhalak-events:" + userId, JSON.stringify([event, ...events].slice(0, 30)));
  } catch {}
}

export function clearGuestPhotos(userId: string) {
  recentPhotos.delete(userId);
}

