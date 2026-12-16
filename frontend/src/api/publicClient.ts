const PUBLIC_API_BASE = "/api/public";
const CITIZEN_TOKEN_KEY = "cidadaopulse_citizen_token";

export interface PublicStoreConfig {
  app_name: string;
  google_enabled: boolean;
  google_client_id: string;
  apple_enabled: boolean;
  apple_client_id: string;
  segid_enabled?: boolean;
  segid_mode?: "oidc" | "homologacao" | string;
  segid_issuer_url?: string;
  segid_allowed_domains?: string;
}

export interface CitizenUserProfile {
  id: number;
  name: string;
  email: string;
  provider: "local" | "google" | "apple" | "segid" | string;
  avatar_url: string;
}

export interface PublicStarBucket {
  stars: number;
  count: number;
  pct: number;
}

export interface PublicReviewItem {
  id: number;
  system_id: number;
  author_name: string;
  author_provider: string;
  stars: number;
  category: "elogio" | "sugestao" | "bug" | "acesso" | "geral" | string;
  comment: string;
  sentiment: "positivo" | "neutro" | "negativo" | string;
  sentiment_reason: string;
  admin_reply: string;
  admin_reply_author: string;
  admin_replied_at: string | null;
  is_mine: boolean;
  created_at: string | null;
  updated_at: string | null;
}

export interface PublicSystemSummary {
  id: number;
  name: string;
  slug: string;
  description: string;
  access_scope: "externo" | "interno";
  has_official_app_stores?: boolean;
  google_play_url?: string;
  apple_store_url?: string;
  official_store_stars?: number | null;
  official_store_ratings_count?: number;
  google_play_stars?: number | null;
  google_play_ratings_count?: number;
  apple_store_stars?: number | null;
  apple_store_ratings_count?: number;
  locked: boolean;
  can_review: boolean;
  lock_reason: string;
  citizen_area: string;
  organization_type: string;
  state_uf: string;
  municipality: string;
  stage: string;
  uses_ai: string;
  urls: string[];
  stars: number;
  rating_label: string;
  total_evaluations: number;
  citizen_reviews_count: number;
  citizen_avg_stars: number | null;
  star_distribution: PublicStarBucket[];
}

export interface PublicSystemDetail extends PublicSystemSummary {
  reviews: PublicReviewItem[];
  my_review: PublicReviewItem | null;
}

export function getCitizenToken(): string {
  try {
    return localStorage.getItem(CITIZEN_TOKEN_KEY) || "";
  } catch {
    return "";
  }
}

export function setCitizenToken(token: string): void {
  try {
    if (token) localStorage.setItem(CITIZEN_TOKEN_KEY, token);
    else localStorage.removeItem(CITIZEN_TOKEN_KEY);
  } catch {
    // ignore storage errors
  }
}

async function pubRequest<T>(path: string, options?: RequestInit): Promise<T> {
  const token = getCitizenToken();
  const authHeader: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
  const res = await fetch(`${PUBLIC_API_BASE}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...authHeader,
      ...(options?.headers || {}),
    },
  });
  if (!res.ok) {
    let msg = `Erro HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (data?.detail) msg = String(data.detail);
    } catch {
      const txt = await res.text();
      if (txt) msg = txt;
    }
    throw new Error(msg);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

export const publicApi = {
  getConfig: () => pubRequest<PublicStoreConfig>("/config"),
  getMe: () => pubRequest<{ authenticated: boolean; user: CitizenUserProfile | null }>("/auth/me"),
  register: async (payload: { name: string; email: string; password: string }) => {
    const res = await pubRequest<{ user: CitizenUserProfile; token: string }>("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    setCitizenToken(res.token);
    return res;
  },
  login: async (payload: { email: string; password: string }) => {
    const res = await pubRequest<{ user: CitizenUserProfile; token: string }>("/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    setCitizenToken(res.token);
    return res;
  },
  loginGoogle: async (credential: string) => {
    const res = await pubRequest<{ user: CitizenUserProfile; token: string }>("/auth/google", {
      method: "POST",
      body: JSON.stringify({ credential }),
    });
    setCitizenToken(res.token);
    return res;
  },
  loginApple: async (credential: string, name?: string) => {
    const res = await pubRequest<{ user: CitizenUserProfile; token: string }>("/auth/apple", {
      method: "POST",
      body: JSON.stringify({ credential, name }),
    });
    setCitizenToken(res.token);
    return res;
  },
  loginSegId: async (payload: {
    identifier: string;
    password: string;
    name?: string;
    mode: "login" | "register";
  }) => {
    const res = await pubRequest<{ user: CitizenUserProfile; token: string }>("/auth/segid", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    setCitizenToken(res.token);
    return res;
  },
  logout: () => setCitizenToken(""),

  listSystems: () => pubRequest<PublicSystemSummary[]>("/systems"),
  getSystemDetail: (slugOrId: string) => pubRequest<PublicSystemDetail>(`/systems/${encodeURIComponent(slugOrId)}`),
  submitReview: (
    systemId: number,
    payload: { stars: number; category: string; comment: string }
  ) =>
    pubRequest<PublicReviewItem>(`/systems/${systemId}/reviews`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteReview: (reviewId: number) => pubRequest<void>(`/reviews/${reviewId}`, { method: "DELETE" }),
};
