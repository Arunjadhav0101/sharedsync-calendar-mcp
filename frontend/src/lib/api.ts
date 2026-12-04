import type {
  AuthConfig,
  AuthUser,
  CalendarEvent,
  ConflictResponse,
} from "./types";

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:4000";

const TOKEN_STORAGE_KEY = "shared_cal_session_token";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export function getGoogleLoginUrl(): string {
  const redirect = typeof window !== "undefined" ? window.location.origin : "";
  return `${API_BASE}/auth/google/login?redirect=${encodeURIComponent(redirect)}`;
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const errMsg =
      data?.message ||
      data?.detail?.message ||
      (typeof data?.detail === "string" ? data.detail : null) ||
      `Request failed (${res.status})`;
    const err: any = new Error(errMsg);
    err.status = res.status;
    err.payload = data;
    throw err;
  }
  return data as T;
}

export async function fetchAuthConfig(): Promise<AuthConfig> {
  return apiFetch<AuthConfig>("/auth/config");
}

export async function fetchCurrentUser(): Promise<{
  user: AuthUser;
  mcpToken: string;
  mcpEndpoint: string;
} | null> {
  try {
    return await apiFetch<{
      user: AuthUser;
      mcpToken: string;
      mcpEndpoint: string;
    }>("/auth/me");
  } catch {
    return null;
  }
}

export async function demoLogin(email: string, name?: string): Promise<{
  token: string;
  user: AuthUser;
  mcpToken: string;
}> {
  const res = await apiFetch<{ token: string; user: AuthUser; mcpToken: string }>(
    "/auth/demo-login",
    {
      method: "POST",
      body: JSON.stringify({ email, name }),
    }
  );
  setStoredToken(res.token);
  return res;
}

export async function logout(): Promise<void> {
  setStoredToken(null);
  await apiFetch("/auth/logout", { method: "POST" }).catch(() => {});
}

export async function fetchEvents(params?: {
  timeMin?: string;
  timeMax?: string;
  sync?: boolean;
}): Promise<{ events: CalendarEvent[]; syncedAt: string; authMode: string }> {
  const qs = new URLSearchParams();
  if (params?.timeMin) qs.set("timeMin", params.timeMin);
  if (params?.timeMax) qs.set("timeMax", params.timeMax);
  if (params?.sync === false) qs.set("sync", "false");
  const query = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch(`/events${query}`);
}

export async function createEvent(input: {
  title: string;
  description?: string;
  start: string;
  end: string;
  timeZone: string;
}): Promise<{ event: CalendarEvent }> {
  return apiFetch("/events", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function updateEvent(
  id: string,
  input: {
    title?: string;
    description?: string;
    start?: string;
    end?: string;
    timeZone?: string;
  }
): Promise<{ event: CalendarEvent }> {
  return apiFetch(`/events/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

export async function deleteEvent(id: string): Promise<{ ok: boolean; deletedId: string }> {
  return apiFetch(`/events/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
}

export function isConflictError(err: any): err is { status: 409; payload: ConflictResponse } {
  return err?.status === 409 && err?.payload?.error === "conflict_detected";
}
