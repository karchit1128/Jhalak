const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api";

export type Photographer = {
  id: string;
  name: string;
  email: string;
  has_drive_access: boolean;
  created_at: string;
};

export type EventSearchSession = {
  id: string;
  guest_name: string | null;
  guest_phone: string | null;
  guest_email: string | null;
  match_count: number;
  searched_at: string;
};
export type Event = {
  id: string;
  name: string;
  slug: string;
  drive_folder_id: string;
  status: string;
  published: boolean;
  gallery_browsing: boolean;
  sync_status: string;
  sync_error: string | null;
  last_synced_at: string | null;
  photos_total: number;
  photos_indexed: number;
  photos_pending: number;
  photos_processing: number;
  photos_failed: number;
  photos_searchable: number;
  photos_no_face: number;
  failed_photos: { filename: string; reason: string }[];
  search_count: number;
  last_searched_at: string | null;
  recent_searches: EventSearchSession[];
  public_url: string;
  created_at: string;
};

export type DashboardStats = {
  events_count: number;
  ready_events_count: number;
  photos_total: number;
  photos_indexed: number;
  searches_total: number;
  matches_total: number;
};

export type GuestSearch = {
  id: string;
  event_id: string;
  event_name: string;
  guest_name: string | null;
  guest_phone: string | null;
  guest_email: string | null;
  match_count: number;
  searched_at: string;
};
export type EventListResponse = {
  stats: DashboardStats;
  events: Event[];
  guest_searches: GuestSearch[];
  guest_searches_has_more: boolean;
  worker_seen_at: string | null;
};

export type EventReindexResult = {
  queued: number;
  reset: number;
  photos_total: number;
};

export type DriveFolder = {
  id: string;
  name: string;
};

export type DriveFolderListResponse = {
  current_folder_id: string;
  current_folder_name: string;
  parent_folder_id: string | null;
  folders: DriveFolder[];
  next_page_token: string | null;
};

async function apiFetch<T>(
  path: string,
  accessToken: string,
  options?: RequestInit
): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: {
      Authorization: `Bearer ${accessToken}`,
      "Content-Type": "application/json",
      ...options?.headers,
    },
  });

  if (!res.ok) {
    const error = await res.json().catch(() => ({ detail: res.statusText }));
    const detail = Array.isArray(error.detail) ? error.detail.map((item: {msg: string}) => item.msg).join(". ") : error.detail;
    throw new Error(detail ?? "API request failed");
  }

  if (res.status === 204) {
    return undefined as T;
  }

  return res.json() as Promise<T>;
}

export async function syncProfile(
  accessToken: string,
  tokens: { provider_token?: string; provider_refresh_token?: string }
) {
  return apiFetch<Photographer>("/auth/sync-profile", accessToken, {
    method: "POST",
    body: JSON.stringify(tokens),
  });
}

export async function getMe(accessToken: string) {
  return apiFetch<Photographer>("/auth/me", accessToken);
}

export function getAccess(accessToken: string) {
  return apiFetch<{ admin: boolean; organizer: boolean }>("/auth/access", accessToken, { cache: "no-store" });
}

export function listOrganizers(accessToken: string) {
  return apiFetch<string[]>("/auth/organizers", accessToken, { cache: "no-store" });
}

export function grantOrganizer(accessToken: string, email: string) {
  return apiFetch<void>("/auth/organizers", accessToken, { method: "POST", body: JSON.stringify({ email }) });
}

export function revokeOrganizer(accessToken: string, email: string) {
  return apiFetch<void>("/auth/organizers/" + encodeURIComponent(email), accessToken, { method: "DELETE" });
}

export async function listEvents(
  accessToken: string,
  status: "active" | "archived" | "all" = "active",
  guestPage = 1,
  slug?: string,
  signal?: AbortSignal,
) {
  const query = new URLSearchParams({ status, guest_page: String(guestPage), overview: slug ? "false" : "true" });
  if (slug) query.set("slug", slug);
  return apiFetch<EventListResponse>("/events?" + query, accessToken, { cache: "no-store", signal });
}

export async function createEvent(
  accessToken: string,
  body: { name: string; slug?: string; drive_folder_id: string; include_subfolders?: boolean }
) {
  return apiFetch<Event>("/events", accessToken, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function deleteEvent(accessToken: string, eventId: string) {
  return apiFetch<void>(`/events/${eventId}`, accessToken, { method: "DELETE" });
}

export async function deleteGuestSearch(accessToken: string, sessionId: string) {
  return apiFetch<void>(`/events/search-sessions/${sessionId}`, accessToken, {
    method: "DELETE",
  });
}

export async function restoreEvent(accessToken: string, eventId: string) {
  return apiFetch<Event>(`/events/${eventId}/restore`, accessToken, { method: "POST" });
}

export async function permanentlyDeleteEvent(accessToken: string, eventId: string) {
  return apiFetch<void>(`/events/${eventId}/permanent`, accessToken, { method: "DELETE" });
}

export async function syncEvent(accessToken: string, eventId: string) {
  return apiFetch<{ status: string }>(`/events/${eventId}/sync`, accessToken, {
    method: "POST",
  });
}

export async function reindexEvent(accessToken: string, eventId: string) {
  return apiFetch<EventReindexResult>(`/events/${eventId}/reindex`, accessToken, {
    method: "POST",
  });
}

export async function listDriveFolders(accessToken: string, parentId?: string, pageToken?: string) {
  const query = new URLSearchParams();
  if (parentId) query.set("parent_id", parentId);
  if (pageToken) query.set("page_token", pageToken);
  return apiFetch<DriveFolderListResponse>(`/events/drive-folders?${query}`, accessToken);
}

export async function checkDriveFolder(accessToken: string, link: string) {
  return apiFetch<{ name: string; photos: number; has_more: boolean }>(`/events/drive-folder-check?link=${encodeURIComponent(link)}`, accessToken);
}

export async function retryFailedPhotos(accessToken: string, eventId: string) {
  return apiFetch<{ queued: number }>(`/events/${eventId}/retry-failed`, accessToken, { method: "POST" });
}

export async function setEventPublished(accessToken: string, eventId: string, published: boolean) {
  return apiFetch<Event>(`/events/${eventId}/${published ? "publish" : "unpublish"}`, accessToken, { method: "POST" });
}

export type GuestFolder = { slug: string; name: string };

export function listGuestFolders(accessToken: string) {
  return apiFetch<GuestFolder[]>("/public/my-events", accessToken, { cache: "no-store" });
}

export function joinGuestEvent(accessToken: string, slug: string) {
  return apiFetch<GuestFolder>("/public/events/" + encodeURIComponent(slug) + "/join", accessToken, { method: "POST" });
}

