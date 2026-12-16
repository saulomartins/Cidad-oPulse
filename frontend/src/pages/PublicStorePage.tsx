import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {
  ArrowLeft,
  Building2,
  Check,
  Copy,
  ExternalLink,
  Globe,
  KeyRound,
  Loader2,
  Lock,
  LogIn,
  LogOut,
  Mail,
  MapPin,
  MessageSquare,
  Radio,
  Search,
  Send,
  ShieldCheck,
  Smartphone,
  Sparkles,
  Star,
  Store,
  Trash2,
  User,
  X,
} from "lucide-react";
import {
  publicApi,
  type CitizenUserProfile,
  type PublicStoreConfig,
  type PublicSystemDetail,
  type PublicSystemSummary,
} from "../api/publicClient";
import { StarRow } from "../components/StarRatingCard";

declare global {
  interface Window {
    AppleID?: {
      auth: {
        init: (cfg: Record<string, unknown>) => void;
        signIn: () => Promise<{
          authorization?: { id_token?: string };
          user?: { name?: { firstName?: string; lastName?: string } };
        }>;
      };
    };
  }
}

const STAR_LABELS: Record<number, string> = {
  1: "Muito ruim",
  2: "Ruim",
  3: "Regular",
  4: "Muito bom",
  5: "Excelente",
};

const CATEGORY_OPTIONS = [
  { value: "elogio", label: "Elogio", cls: "bg-emerald-50 text-emerald-800 border-emerald-200" },
  { value: "sugestao", label: "Sugestão", cls: "bg-indigo-50 text-indigo-800 border-indigo-200" },
  { value: "bug", label: "Erro / Bug", cls: "bg-rose-50 text-rose-800 border-rose-200" },
  { value: "acesso", label: "Acesso / Login", cls: "bg-amber-50 text-amber-800 border-amber-200" },
  { value: "geral", label: "Opinião Geral", cls: "bg-slate-100 text-slate-700 border-slate-200" },
];

function extractSlugFromPath(): string | null {
  const path = window.location.pathname.replace(/\/+$/, "");
  if (path === "/avaliar") return null;
  const match = path.match(/^\/avaliar\/([^/]+)$/);
  return match ? decodeURIComponent(match[1]) : null;
}

export function PublicStorePage() {
  const [config, setConfig] = useState<PublicStoreConfig | null>(null);
  const [user, setUser] = useState<CitizenUserProfile | null>(null);
  const [systems, setSystems] = useState<PublicSystemSummary[]>([]);
  const [selectedSlug, setSelectedSlug] = useState<string | null>(() => extractSlugFromPath());
  const [detail, setDetail] = useState<PublicSystemDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [areaFilter, setAreaFilter] = useState("");
  const [catalogTab, setCatalogTab] = useState<"externo" | "interno">("externo");
  const [copiedSlug, setCopiedSlug] = useState<string | null>(null);

  // Auth modal state
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [authChannel, setAuthChannel] = useState<"cidadao" | "segid">("cidadao");
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [authName, setAuthName] = useState("");
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [segIdIdentifier, setSegIdIdentifier] = useState("");
  const [segIdName, setSegIdName] = useState("");
  const [segIdPassword, setSegIdPassword] = useState("");
  const [segIdMode, setSegIdMode] = useState<"login" | "register">("login");
  const [authBusy, setAuthBusy] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const googleBtnRef = useRef<HTMLDivElement | null>(null);

  // Review composer state
  const [reviewStars, setReviewStars] = useState<number>(5);
  const [hoverStars, setHoverStars] = useState<number>(0);
  const [reviewCategory, setReviewCategory] = useState<string>("geral");
  const [reviewComment, setReviewComment] = useState<string>("");
  const [submittingReview, setSubmittingReview] = useState(false);
  const [reviewNotice, setReviewNotice] = useState<string | null>(null);
  const [reviewError, setReviewError] = useState<string | null>(null);

  const loadCatalogAndSession = useCallback(async () => {
    setLoading(true);
    try {
      const [cfg, me, list] = await Promise.all([
        publicApi.getConfig(),
        publicApi.getMe().catch(() => ({ authenticated: false, user: null })),
        publicApi.listSystems(),
      ]);
      setConfig(cfg);
      setUser(me.user);
      setSystems(list);
      if (me.user?.provider === "segid") {
        setCatalogTab("interno");
      } else {
        setCatalogTab("externo");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  const loadDetail = useCallback(async (slug: string) => {
    setLoading(true);
    try {
      const d = await publicApi.getSystemDetail(slug);
      setDetail(d);
      if (d.my_review) {
        setReviewStars(d.my_review.stars);
        setReviewCategory(d.my_review.category || "geral");
        setReviewComment(d.my_review.comment);
      } else {
        setReviewStars(5);
        setReviewCategory("geral");
        setReviewComment("");
      }
    } catch {
      setDetail(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadCatalogAndSession();
  }, [loadCatalogAndSession]);

  useEffect(() => {
    if (selectedSlug) {
      loadDetail(selectedSlug);
    } else {
      setDetail(null);
    }
  }, [selectedSlug, loadDetail]);

  useEffect(() => {
    const onPop = () => setSelectedSlug(extractSlugFromPath());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const navigateToSystem = (slug: string | null) => {
    const nextUrl = slug ? `/avaliar/${encodeURIComponent(slug)}` : "/avaliar";
    window.history.pushState({}, "", nextUrl);
    setSelectedSlug(slug);
    setReviewNotice(null);
    setReviewError(null);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  // Render Google Sign-In button inside Citizen Auth Modal when open on citizen channel
  useEffect(() => {
    if (!authModalOpen || authChannel !== "cidadao" || !config?.google_client_id) return;

    const initGoogle = () => {
      if (!window.google?.accounts?.id || !googleBtnRef.current) return;
      googleBtnRef.current.innerHTML = "";
      window.google.accounts.id.initialize({
        client_id: config.google_client_id,
        callback: async (resp) => {
          if (!resp.credential) return;
          setAuthBusy(true);
          setAuthError(null);
          try {
            const res = await publicApi.loginGoogle(resp.credential);
            setUser(res.user);
            setCatalogTab("externo");
            setAuthModalOpen(false);
            await Promise.all([
              publicApi.listSystems().then(setSystems),
              selectedSlug ? loadDetail(selectedSlug) : Promise.resolve(),
            ]);
          } catch (err) {
            setAuthError(err instanceof Error ? err.message : "Erro ao entrar com Google.");
          } finally {
            setAuthBusy(false);
          }
        },
      });
      window.google.accounts.id.renderButton(googleBtnRef.current, {
        theme: "outline",
        size: "large",
        width: 350,
        text: "continue_with",
        shape: "pill",
        locale: "pt-BR",
      });
    };

    const existing = document.getElementById("google-gsi-script");
    if (existing) {
      setTimeout(initGoogle, 50);
      return;
    }
    const script = document.createElement("script");
    script.id = "google-gsi-script";
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.defer = true;
    script.onload = initGoogle;
    document.head.appendChild(script);
  }, [authModalOpen, authChannel, config?.google_client_id, selectedSlug, loadDetail]);

  const handleAppleSignIn = async () => {
    if (!config?.apple_client_id) {
      setAuthError(
        "Login com Apple disponível assim que o APPLE_CLIENT_ID (Apple Developer) for configurado. Enquanto isso, você pode entrar com Google (Gmail) ou criar sua conta abaixo em 10 segundos."
      );
      return;
    }
    setAuthBusy(true);
    setAuthError(null);
    try {
      if (!window.AppleID) {
        await new Promise<void>((resolve, reject) => {
          const s = document.createElement("script");
          s.src = "https://appleid.cdn-apple.com/appleauth/static/jsapi/appleid/1/en_US/appleid.auth.js";
          s.onload = () => resolve();
          s.onerror = () => reject(new Error("Falha ao carregar SDK da Apple."));
          document.head.appendChild(s);
        });
      }
      window.AppleID?.auth.init({
        clientId: config.apple_client_id,
        scope: "name email",
        redirectURI: window.location.origin + "/avaliar",
        usePopup: true,
      });
      const resp = await window.AppleID?.auth.signIn();
      const idToken = resp?.authorization?.id_token;
      if (!idToken) throw new Error("Login com Apple cancelado.");
      const fullName = [resp?.user?.name?.firstName, resp?.user?.name?.lastName].filter(Boolean).join(" ");
      const res = await publicApi.loginApple(idToken, fullName || undefined);
      setUser(res.user);
      setCatalogTab("externo");
      setAuthModalOpen(false);
      await Promise.all([
        publicApi.listSystems().then(setSystems),
        selectedSlug ? loadDetail(selectedSlug) : Promise.resolve(),
      ]);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Não foi possível entrar com a conta Apple.");
    } finally {
      setAuthBusy(false);
    }
  };

  const handleLocalAuth = async (e: FormEvent) => {
    e.preventDefault();
    setAuthBusy(true);
    setAuthError(null);
    try {
      const res =
        authMode === "register"
          ? await publicApi.register({
              name: authName.trim(),
              email: authEmail.trim(),
              password: authPassword,
            })
          : await publicApi.login({
              email: authEmail.trim(),
              password: authPassword,
            });
      setUser(res.user);
      setCatalogTab("externo");
      setAuthModalOpen(false);
      setAuthPassword("");
      await Promise.all([
        publicApi.listSystems().then(setSystems),
        selectedSlug ? loadDetail(selectedSlug) : Promise.resolve(),
      ]);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Erro na autenticação.");
    } finally {
      setAuthBusy(false);
    }
  };

  const handleSegIdAuth = async (e: FormEvent) => {
    e.preventDefault();
    setAuthBusy(true);
    setAuthError(null);
    try {
      const res = await publicApi.loginSegId({
        identifier: segIdIdentifier.trim(),
        password: segIdPassword,
        name: segIdMode === "register" ? segIdName.trim() : undefined,
        mode: segIdMode,
      });
      setUser(res.user);
      setCatalogTab("interno");
      setAuthModalOpen(false);
      setSegIdPassword("");
      await Promise.all([
        publicApi.listSystems().then(setSystems),
        selectedSlug ? loadDetail(selectedSlug) : Promise.resolve(),
      ]);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Erro na autenticação SEG.ID.");
    } finally {
      setAuthBusy(false);
    }
  };

  const openAuthModal = (channel: "cidadao" | "segid" = "cidadao") => {
    setAuthError(null);
    setAuthChannel(channel);
    setAuthModalOpen(true);
  };

  const handleLogoutCitizen = async () => {
    publicApi.logout();
    setUser(null);
    setCatalogTab("externo");
    await Promise.all([
      publicApi.listSystems().then(setSystems),
      selectedSlug ? loadDetail(selectedSlug) : Promise.resolve(),
    ]);
  };

  const handleSubmitReview = async (e: FormEvent) => {
    e.preventDefault();
    if (!detail) return;
    if (!user) {
      setAuthModalOpen(true);
      return;
    }
    if (reviewComment.trim().length < 5) {
      setReviewError("Escreva um comentário com pelo menos 5 caracteres sobre sua experiência.");
      return;
    }
    setSubmittingReview(true);
    setReviewError(null);
    setReviewNotice(null);
    try {
      await publicApi.submitReview(detail.id, {
        stars: reviewStars,
        category: reviewCategory,
        comment: reviewComment.trim(),
      });
      setReviewNotice(
        "Obrigado! Sua avaliação foi registrada e enviada automaticamente para a análise de sentimento deste sistema."
      );
      await Promise.all([loadDetail(detail.slug), publicApi.listSystems().then(setSystems)]);
    } catch (err) {
      setReviewError(err instanceof Error ? err.message : "Erro ao enviar avaliação.");
    } finally {
      setSubmittingReview(false);
    }
  };

  const handleDeleteReview = async (reviewId: number) => {
    if (!detail || !window.confirm("Deseja remover sua avaliação deste sistema?")) return;
    await publicApi.deleteReview(reviewId);
    setReviewNotice("Sua avaliação foi removida.");
    setReviewComment("");
    setReviewStars(5);
    await Promise.all([loadDetail(detail.slug), publicApi.listSystems().then(setSystems)]);
  };

  const copyShareUrl = async (slug?: string) => {
    const url = slug
      ? `${window.location.origin}/avaliar/${encodeURIComponent(slug)}`
      : `${window.location.origin}/avaliar`;
    try {
      await navigator.clipboard.writeText(url);
      setCopiedSlug(slug || "_all");
      setTimeout(() => setCopiedSlug(null), 2000);
    } catch {
      // ignore
    }
  };

  const externalSystems = systems.filter((s) => (s.access_scope || "externo") !== "interno");
  const internalSystems = systems.filter((s) => s.access_scope === "interno");
  const activeTabSystems = catalogTab === "interno" ? internalSystems : externalSystems;

  const areas = Array.from(new Set(activeTabSystems.map((s) => s.citizen_area))).filter(Boolean);
  const filteredSystems = activeTabSystems.filter((s) => {
    if (areaFilter && s.citizen_area !== areaFilter) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      return (
        s.name.toLowerCase().includes(q) ||
        s.description.toLowerCase().includes(q) ||
        s.citizen_area.toLowerCase().includes(q)
      );
    }
    return true;
  });
  const isSegIdUser = user?.provider === "segid";

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      {/* Top Public Storefront Navbar */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3.5 sm:px-6">
          <button
            type="button"
            onClick={() => navigateToSystem(null)}
            className="flex items-center gap-2.5 text-left"
          >
            <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-600 to-cyan-500 text-white shadow-md">
              <Store className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-base font-extrabold tracking-tight text-slate-900">
                  CidadãoPulse
                </span>
                <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-bold uppercase text-indigo-700">
                  Portal de Avaliações
                </span>
              </div>
              <p className="text-[11px] text-slate-500">
                Avalie sistemas e aplicativos públicos — sua opinião melhora os serviços ao cidadão
              </p>
            </div>
          </button>

          <div className="flex items-center gap-2.5">
            {user ? (
              <div className="flex items-center gap-2 rounded-full border border-slate-200 bg-slate-50 py-1 pl-2.5 pr-1.5 text-xs">
                {user.avatar_url ? (
                  <img
                    src={user.avatar_url}
                    alt={user.name}
                    className="h-6 w-6 rounded-full object-cover"
                  />
                ) : (
                  <span className="flex h-6 w-6 items-center justify-center rounded-full bg-indigo-600 text-[11px] font-bold text-white">
                    {user.name.slice(0, 1).toUpperCase()}
                  </span>
                )}
                <div className="hidden sm:block">
                  <div className="font-bold leading-tight text-slate-800">{user.name}</div>
                  <div className="text-[10px] text-slate-500">
                    {user.provider === "segid"
                      ? "SEG.ID • Interno"
                      : user.provider === "google"
                      ? "Conta Google • Externo"
                      : user.provider === "apple"
                      ? "Conta Apple • Externo"
                      : "Conta Cidadão • Externo"}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={handleLogoutCitizen}
                  className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-600 shadow-sm hover:bg-rose-50 hover:text-rose-700"
                >
                  <LogOut className="h-3 w-3" /> Sair
                </button>
              </div>
            ) : (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => openAuthModal("segid")}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-violet-300 bg-violet-50 px-3.5 py-2 text-xs font-semibold text-violet-900 shadow-sm hover:bg-violet-100"
                  title="Acesso institucional para avaliar sistemas de uso interno do órgão"
                >
                  <Building2 className="h-3.5 w-3.5" /> Entrar com SEG.ID
                </button>
                <button
                  type="button"
                  onClick={() => openAuthModal("cidadao")}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow-sm hover:bg-indigo-700"
                >
                  <LogIn className="h-3.5 w-3.5" /> Entrar (Cidadão)
                </button>
              </div>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
        {loading && !detail && systems.length === 0 ? (
          <div className="flex items-center justify-center py-24 text-sm text-slate-500">
            <Loader2 className="mr-2 h-5 w-5 animate-spin text-indigo-600" /> Carregando sistemas públicos...
          </div>
        ) : selectedSlug && detail ? (
          /* ================= SYSTEM DETAIL & REVIEW PAGE ================= */
          <div className="space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => navigateToSystem(null)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 shadow-sm hover:bg-slate-50"
              >
                <ArrowLeft className="h-3.5 w-3.5" /> Voltar para a loja de sistemas
              </button>

              <button
                type="button"
                onClick={() => copyShareUrl(detail.slug)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-indigo-200 bg-indigo-50 px-3.5 py-2 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
              >
                {copiedSlug === detail.slug ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-emerald-600" /> Link copiado!
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5" /> Compartilhar link de avaliação
                  </>
                )}
              </button>
            </div>

            {/* App Store Hero Card */}
            <div className="rounded-3xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
              <div className="grid gap-6 lg:grid-cols-12">
                <div className="space-y-4 lg:col-span-7">
                  <div className="flex items-start gap-4">
                    <div className="flex h-16 w-16 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-600 to-cyan-500 text-2xl font-extrabold text-white shadow-lg">
                      {detail.name.slice(0, 2).toUpperCase()}
                    </div>
                    <div>
                      <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">
                        {detail.name}
                      </h1>
                      <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-600">
                        <span
                          className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 font-bold ${
                            detail.access_scope === "interno"
                              ? "bg-violet-100 text-violet-900"
                              : "bg-sky-100 text-sky-900"
                          }`}
                        >
                          {detail.access_scope === "interno" ? (
                            <>
                              <Building2 className="h-3 w-3" /> Uso Interno do Órgão (SEG.ID)
                            </>
                          ) : (
                            <>
                              <Globe className="h-3 w-3" /> Uso Externo (Cidadão)
                            </>
                          )}
                        </span>
                        {detail.has_official_app_stores && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-0.5 font-bold text-emerald-900">
                            <Smartphone className="h-3 w-3" /> App Oficial (Google Play / App Store)
                          </span>
                        )}
                        <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 font-semibold text-indigo-700">
                          {detail.citizen_area}
                        </span>
                        <span>{detail.organization_type}</span>
                        {(detail.municipality || detail.state_uf) && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 font-semibold text-emerald-700">
                            <MapPin className="h-3 w-3" />
                            {[detail.municipality, detail.state_uf].filter(Boolean).join(" / ")}
                          </span>
                        )}
                      </div>
                    </div>
                  </div>

                  <p className="whitespace-pre-line text-sm leading-relaxed text-slate-700">
                    {detail.description}
                  </p>

                  {detail.urls.length > 0 && (
                    <div className="flex flex-wrap gap-2 pt-1">
                      {detail.urls.slice(0, 3).map((u) => (
                        <a
                          key={u}
                          href={u}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-50"
                        >
                          Acessar link oficial <ExternalLink className="h-3 w-3" />
                        </a>
                      ))}
                    </div>
                  )}
                </div>

                {/* Right: 5-Star Summary + Bars */}
                <div className="rounded-2xl border border-amber-100 bg-gradient-to-b from-amber-50/70 to-white p-5 lg:col-span-5">
                  <div className="flex items-center gap-5">
                    <div className="text-center">
                      <div className="text-5xl font-extrabold text-slate-900">
                        {detail.total_evaluations > 0 || detail.official_store_stars
                          ? detail.stars.toFixed(1).replace(".", ",")
                          : "—"}
                      </div>
                      <div className="mt-1">
                        <StarRow stars={detail.stars} size="md" />
                      </div>
                      <div className="mt-1 text-[11px] font-semibold text-slate-500">
                        {detail.total_evaluations.toLocaleString("pt-BR")}{" "}
                        {detail.has_official_app_stores ? "avaliações nas lojas" : "avaliações"}
                      </div>
                    </div>

                    <div className="flex-1 space-y-1.5">
                      {detail.star_distribution.map((b) => (
                        <div key={b.stars} className="flex items-center gap-2 text-xs">
                          <span className="w-4 text-right font-bold text-slate-700">{b.stars}</span>
                          <div className="h-2 flex-1 overflow-hidden rounded-full bg-slate-100">
                            <div
                              className={`h-full rounded-full ${
                                b.stars >= 4
                                  ? "bg-emerald-500"
                                  : b.stars === 3
                                  ? "bg-amber-400"
                                  : "bg-rose-500"
                              }`}
                              style={{ width: `${Math.max(b.count > 0 ? 5 : 0, b.pct)}%` }}
                            />
                          </div>
                          <span className="w-8 text-right font-mono text-[11px] text-slate-500">
                            {b.count}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                  {detail.has_official_app_stores && (
                    <div className="mt-3 flex flex-wrap gap-1.5 border-t border-amber-100 pt-2.5 text-[11px]">
                      {detail.google_play_stars !== null && detail.google_play_stars !== undefined && (
                        <span className="rounded-full border border-emerald-200 bg-white px-2.5 py-0.5 font-bold text-emerald-800">
                          Google Play: {detail.google_play_stars.toFixed(1).replace(".", ",")}★
                          {(detail.google_play_ratings_count ?? 0) > 0
                            ? ` (${(detail.google_play_ratings_count ?? 0).toLocaleString("pt-BR")})`
                            : ""}
                        </span>
                      )}
                      {detail.apple_store_stars !== null && detail.apple_store_stars !== undefined && (
                        <span className="rounded-full bg-slate-900 px-2.5 py-0.5 font-bold text-white">
                          App Store: {detail.apple_store_stars.toFixed(1).replace(".", ",")}★
                          {(detail.apple_store_ratings_count ?? 0) > 0
                            ? ` (${(detail.apple_store_ratings_count ?? 0).toLocaleString("pt-BR")})`
                            : ""}
                        </span>
                      )}
                    </div>
                  )}
                  <p className="mt-3 border-t border-amber-100 pt-2.5 text-[11px] text-slate-600">
                    <Sparkles className="mr-1 inline h-3.5 w-3.5 text-indigo-600" />
                    {detail.has_official_app_stores ? (
                      <>
                        Nota oficial consolidada da <strong>Google Play / Apple App Store</strong> •{" "}
                        <strong>{detail.citizen_reviews_count}</strong> comentário(s) escrito(s) sincronizado(s) das lojas.
                      </>
                    ) : (
                      <>
                        <strong>{detail.citizen_reviews_count}</strong> avaliação(ões) direta(s) de usuários autenticados nesta loja (isoladas das redes sociais).
                      </>
                    )}
                  </p>
                </div>
              </div>
            </div>

            {/* Review Composer Card OR Official App Store Redirect Banner */}
            {detail.has_official_app_stores ? (
              <div className="rounded-3xl border border-emerald-200 bg-gradient-to-br from-emerald-50/70 via-white to-cyan-50/50 p-6 shadow-sm">
                <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
                  <div className="flex items-start gap-3.5">
                    <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-emerald-600 text-white shadow-sm">
                      <Smartphone className="h-5 w-5" />
                    </div>
                    <div>
                      <h2 className="text-lg font-bold text-slate-900">
                        Avalie o {detail.name} diretamente nas Lojas Oficiais
                      </h2>
                      <p className="mt-1 text-xs leading-relaxed text-slate-600">
                        Como este projeto já possui aplicativo publicado na Google Play / Apple App Store, o envio de comentários neste portal fica desabilitado para evitar duplicidade. Deixe sua avaliação diretamente na loja oficial do seu celular — ela já é acompanhada aqui!
                      </p>
                    </div>
                  </div>
                  <div className="flex shrink-0 flex-wrap gap-2.5">
                    {detail.google_play_url && (
                      <a
                        href={detail.google_play_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2.5 text-xs font-bold text-white shadow-sm hover:bg-emerald-700"
                      >
                        Avaliar na Google Play <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    )}
                    {detail.apple_store_url && (
                      <a
                        href={detail.apple_store_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-xs font-bold text-white shadow-sm hover:bg-slate-800"
                      >
                        Avaliar na App Store <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    )}
                  </div>
                </div>
              </div>
            ) : (
            <div className="rounded-3xl border border-indigo-200 bg-white p-6 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-lg font-bold text-slate-900">
                    {detail.my_review ? "Atualizar sua avaliação" : "Avaliar este sistema"}
                  </h2>
                  <p className="text-xs text-slate-500">
                    Conte como foi sua experiência. Seu comentário é analisado por IA para ajudar a equipe a priorizar melhorias reais.
                  </p>
                </div>
                {user && (
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700">
                    <ShieldCheck className="h-3.5 w-3.5" /> Logado como {user.name}
                  </span>
                )}
              </div>

              {detail.locked ? (
                <div className="mt-4 flex flex-col items-center justify-between gap-4 rounded-2xl border border-dashed border-violet-300 bg-violet-50/60 p-6 text-center sm:flex-row sm:text-left">
                  <div className="flex items-start gap-3">
                    <Lock className="mt-0.5 h-5 w-5 shrink-0 text-violet-700" />
                    <div>
                      <p className="text-sm font-bold text-violet-950">
                        {detail.access_scope === "interno"
                          ? "Sistema de Uso Interno do Órgão — Acesso Exclusivo via SEG.ID"
                          : "Sistema de Uso Externo — Acesso Exclusivo via Conta Cidadão (Google/Apple/E-mail)"}
                      </p>
                      <p className="mt-1 text-xs text-violet-900/80">
                        {detail.lock_reason ||
                          (detail.access_scope === "interno"
                            ? "Para acessar e avaliar sistemas internos do órgão, entre com sua conta corporativa SEG.ID."
                            : "Sua sessão SEG.ID acessa apenas sistemas internos. Saia e entre com Google (Gmail), Apple ou conta cidadão para avaliar sistemas externos.")}
                      </p>
                    </div>
                  </div>
                  {detail.access_scope === "interno" ? (
                    <button
                      type="button"
                      onClick={() => openAuthModal("segid")}
                      className="inline-flex shrink-0 items-center gap-2 rounded-xl bg-violet-700 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-violet-800"
                    >
                      <Building2 className="h-4 w-4" /> Entrar com SEG.ID
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={async () => {
                        await handleLogoutCitizen();
                        openAuthModal("cidadao");
                      }}
                      className="inline-flex shrink-0 items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-indigo-700"
                    >
                      <LogIn className="h-4 w-4" /> Trocar para Conta Cidadão
                    </button>
                  )}
                </div>
              ) : !user ? (
                <div className="mt-4 flex flex-col items-center justify-between gap-4 rounded-2xl border border-dashed border-indigo-200 bg-indigo-50/50 p-6 text-center sm:flex-row sm:text-left">
                  <div>
                    <p className="text-sm font-bold text-indigo-950">
                      Entre com Google (Gmail), Apple ou crie uma conta rápida para avaliar
                    </p>
                    <p className="mt-1 text-xs text-indigo-800/80">
                      Identificamos quem avalia para evitar spam e garantir opiniões reais de usuários deste sistema externo.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => openAuthModal("cidadao")}
                    className="inline-flex shrink-0 items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-indigo-700"
                  >
                    <LogIn className="h-4 w-4" /> Entrar para Avaliar
                  </button>
                </div>
              ) : (
                <form onSubmit={handleSubmitReview} className="mt-4 space-y-4">
                  {/* Interactive Star Picker */}
                  <div className="flex flex-wrap items-center gap-3">
                    <span className="text-xs font-bold uppercase tracking-wide text-slate-500">
                      Sua nota:
                    </span>
                    <div className="flex items-center gap-1">
                      {[1, 2, 3, 4, 5].map((n) => {
                        const active = n <= (hoverStars || reviewStars);
                        return (
                          <button
                            key={n}
                            type="button"
                            onMouseEnter={() => setHoverStars(n)}
                            onMouseLeave={() => setHoverStars(0)}
                            onClick={() => setReviewStars(n)}
                            className="rounded-lg p-1 transition hover:scale-110"
                            aria-label={`${n} estrelas`}
                          >
                            <Star
                              className={`h-8 w-8 ${
                                active
                                  ? "fill-amber-400 text-amber-400"
                                  : "fill-slate-100 text-slate-300"
                              }`}
                            />
                          </button>
                        );
                      })}
                    </div>
                    <span className="rounded-full bg-amber-100 px-3 py-1 text-xs font-bold text-amber-900">
                      {reviewStars}★ — {STAR_LABELS[reviewStars]}
                    </span>
                  </div>

                  {/* Category Pills */}
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs font-bold uppercase tracking-wide text-slate-500">
                      Assunto:
                    </span>
                    {CATEGORY_OPTIONS.map((cat) => (
                      <button
                        key={cat.value}
                        type="button"
                        onClick={() => setReviewCategory(cat.value)}
                        className={`rounded-full border px-3 py-1 text-xs font-semibold transition ${
                          reviewCategory === cat.value
                            ? "border-indigo-600 bg-indigo-600 text-white shadow-sm"
                            : cat.cls + " hover:opacity-80"
                        }`}
                      >
                        {cat.label}
                      </button>
                    ))}
                  </div>

                  {/* Comment Textarea */}
                  <div>
                    <textarea
                      required
                      minLength={5}
                      maxLength={2000}
                      rows={4}
                      value={reviewComment}
                      onChange={(e) => setReviewComment(e.target.value)}
                      placeholder={`O que você achou do ${detail.name}? Relate elogios, dificuldades, sugestões ou erros encontrados...`}
                      className="w-full rounded-2xl border border-slate-300 p-3.5 text-sm leading-relaxed focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100"
                    />
                  </div>

                  {reviewError && (
                    <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-700">
                      {reviewError}
                    </div>
                  )}
                  {reviewNotice && (
                    <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-800">
                      {reviewNotice}
                    </div>
                  )}

                  <div className="flex flex-wrap items-center justify-between gap-2">
                    {detail.my_review ? (
                      <button
                        type="button"
                        onClick={() => handleDeleteReview(detail.my_review!.id)}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-white px-3.5 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50"
                      >
                        <Trash2 className="h-3.5 w-3.5" /> Excluir minha avaliação
                      </button>
                    ) : (
                      <span className="text-[11px] text-slate-400">
                        Sua avaliação ficará visível publicamente nesta página.
                      </span>
                    )}

                    <button
                      type="submit"
                      disabled={submittingReview || reviewComment.trim().length < 5}
                      className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-indigo-700 disabled:opacity-50"
                    >
                      {submittingReview ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      ) : (
                        <Send className="h-4 w-4" />
                      )}
                      {submittingReview
                        ? "Analisando e publicando..."
                        : detail.my_review
                        ? "Atualizar Avaliação"
                        : "Publicar Avaliação"}
                    </button>
                  </div>
                </form>
              )}
            </div>
            )}

            {/* Citizen Reviews List */}
            <section className="space-y-3">
              <h3 className="flex items-center gap-2 text-base font-bold text-slate-900">
                <MessageSquare className="h-4 w-4 text-indigo-600" />
                {detail.has_official_app_stores
                  ? `Comentários Recentes das Lojas Oficiais (${detail.reviews.length})`
                  : `Avaliações e Comentários dos Usuários (${detail.reviews.length})`}
              </h3>

              {detail.access_scope === "interno" && detail.locked ? (
                <div className="rounded-2xl border border-dashed border-violet-300 bg-violet-50/50 py-10 text-center text-sm text-violet-900">
                  <Lock className="mx-auto mb-2 h-5 w-5 text-violet-700" />
                  As avaliações de sistemas internos são restritas a servidores autenticados via <strong>SEG.ID</strong>.
                </div>
              ) : detail.reviews.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-slate-300 bg-white py-12 text-center text-sm text-slate-500">
                  {detail.has_official_app_stores ? (
                    <>
                      Ainda não há comentários escritos sincronizados das lojas oficiais para <strong>{detail.name}</strong>. Use os botões acima para avaliar na Google Play ou Apple App Store.
                    </>
                  ) : (
                    <>
                      Ainda não há avaliações diretas neste portal para <strong>{detail.name}</strong>. Seja o primeiro a avaliar!
                    </>
                  )}
                </div>
              ) : (
                <div className="space-y-3">
                  {detail.reviews.map((rev) => {
                    const catObj = CATEGORY_OPTIONS.find((c) => c.value === rev.category);
                    return (
                      <div
                        key={rev.id}
                        className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div className="flex items-center gap-2.5">
                            <span className="flex h-9 w-9 items-center justify-center rounded-full bg-indigo-100 text-xs font-bold text-indigo-800">
                              {rev.author_name.slice(0, 2).toUpperCase()}
                            </span>
                            <div>
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="text-sm font-bold text-slate-900">
                                  {rev.author_name}
                                </span>
                                {rev.is_mine && (
                                  <span className="rounded-full bg-indigo-100 px-2 py-0.5 text-[10px] font-bold text-indigo-800">
                                    Você
                                  </span>
                                )}
                                <span
                                  className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                                    rev.author_provider === "google_play"
                                      ? "bg-emerald-100 text-emerald-800"
                                      : rev.author_provider === "apple_store"
                                      ? "bg-slate-900 text-white"
                                      : "bg-slate-100 text-slate-500"
                                  }`}
                                >
                                  {rev.author_provider === "google_play"
                                    ? "Google Play Store"
                                    : rev.author_provider === "apple_store"
                                    ? "Apple App Store"
                                    : rev.author_provider === "segid"
                                    ? "Servidor verificado via SEG.ID"
                                    : rev.author_provider === "google"
                                    ? "Verificado via Google"
                                    : rev.author_provider === "apple"
                                    ? "Verificado via Apple"
                                    : "Conta verificada"}
                                </span>
                              </div>
                              <div className="mt-0.5 flex items-center gap-2">
                                <StarRow stars={rev.stars} size="sm" />
                                <span className="text-[11px] text-slate-400">
                                  {rev.updated_at
                                    ? new Date(rev.updated_at).toLocaleDateString("pt-BR")
                                    : ""}
                                </span>
                              </div>
                            </div>
                          </div>

                          <div className="flex items-center gap-2">
                            {catObj && (
                              <span
                                className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${catObj.cls}`}
                              >
                                {catObj.label}
                              </span>
                            )}
                            <span
                              className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                                rev.sentiment === "positivo"
                                  ? "bg-emerald-100 text-emerald-800"
                                  : rev.sentiment === "negativo"
                                  ? "bg-rose-100 text-rose-800"
                                  : "bg-slate-100 text-slate-700"
                              }`}
                            >
                              {rev.sentiment}
                            </span>
                          </div>
                        </div>

                        <p className="mt-3 whitespace-pre-line text-sm leading-relaxed text-slate-800">
                          {rev.comment}
                        </p>

                        {rev.admin_reply && (
                          <div className="mt-3.5 rounded-2xl border border-indigo-200 bg-indigo-50/70 p-4">
                            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                              <span className="inline-flex items-center gap-1.5 font-bold text-indigo-900">
                                <ShieldCheck className="h-3.5 w-3.5 text-indigo-600" />
                                Resposta Oficial • {rev.admin_reply_author || "Equipe Oficial"}
                              </span>
                              {rev.admin_replied_at && (
                                <span className="text-[11px] text-indigo-700/80">
                                  {new Date(rev.admin_replied_at).toLocaleDateString("pt-BR")}
                                </span>
                              )}
                            </div>
                            <p className="mt-1.5 whitespace-pre-line text-xs leading-relaxed text-slate-800">
                              {rev.admin_reply}
                            </p>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </section>
          </div>
        ) : (
          /* ================= PUBLIC STOREFRONT CATALOG ================= */
          <div className="space-y-7">
            {/* Hero Banner */}
            <div className="rounded-3xl bg-gradient-to-br from-slate-900 via-indigo-950 to-indigo-900 p-7 text-white shadow-xl sm:p-9">
              <div className="flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
                <div className="max-w-2xl space-y-2.5">
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold text-cyan-300">
                    <Radio className="h-3.5 w-3.5" /> Loja Pública de Sistemas ao Cidadão
                  </span>
                  <h1 className="text-2xl font-extrabold tracking-tight sm:text-3xl">
                    Avalie os aplicativos e sistemas públicos que você usa
                  </h1>
                  <p className="text-sm leading-relaxed text-slate-300">
                    Escolha um sistema abaixo, dê sua nota de 1 a 5 estrelas e deixe seu comentário. Cada avaliação entra direto na nossa análise de sentimento para melhorar os serviços digitais.
                  </p>
                </div>

                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => copyShareUrl()}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-white/10 px-4 py-2.5 text-xs font-semibold text-white backdrop-blur hover:bg-white/20"
                  >
                    {copiedSlug === "_all" ? (
                      <>
                        <Check className="h-4 w-4 text-emerald-300" /> Link da loja copiado!
                      </>
                    ) : (
                      <>
                        <Copy className="h-4 w-4" /> Copiar link da loja
                      </>
                    )}
                  </button>
                </div>
              </div>

              {/* Search & Area Filter */}
              <div className="mt-6 flex flex-col gap-3 sm:flex-row">
                <div className="relative flex-1">
                  <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <input
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Buscar sistema ou aplicativo (ex.: Minha Escola MG, DED+)..."
                    className="w-full rounded-xl border border-white/15 bg-white/10 py-2.5 pl-10 pr-4 text-sm text-white placeholder-slate-300 backdrop-blur focus:border-cyan-400 focus:outline-none"
                  />
                </div>
                {areas.length > 1 && (
                  <select
                    value={areaFilter}
                    onChange={(e) => setAreaFilter(e.target.value)}
                    className="rounded-xl border border-white/15 bg-slate-900/70 px-3.5 py-2.5 text-sm text-white focus:outline-none"
                  >
                    <option value="">Todas as áreas</option>
                    {areas.map((a) => (
                      <option key={a} value={a}>
                        {a}
                      </option>
                    ))}
                  </select>
                )}
              </div>
            </div>

            {/* External (Gmail/Apple) vs Internal (SEG.ID) Store Tabs */}
            <div className="flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white p-3 shadow-sm sm:flex-row sm:items-center sm:justify-between">
              <div className="grid grid-cols-2 gap-2 sm:inline-flex">
                <button
                  type="button"
                  onClick={() => {
                    setCatalogTab("externo");
                    setAreaFilter("");
                  }}
                  className={`inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-xs font-bold transition ${
                    catalogTab === "externo"
                      ? "bg-indigo-600 text-white shadow-sm"
                      : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                  }`}
                >
                  <Globe className="h-4 w-4" />
                  Sistemas Externos ({externalSystems.length})
                  <span className="hidden rounded-full bg-white/20 px-2 py-0.5 text-[10px] sm:inline">
                    Gmail / Apple / Conta
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setCatalogTab("interno");
                    setAreaFilter("");
                  }}
                  className={`inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-xs font-bold transition ${
                    catalogTab === "interno"
                      ? "bg-violet-700 text-white shadow-sm"
                      : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                  }`}
                >
                  <Building2 className="h-4 w-4" />
                  Sistemas Internos ({internalSystems.length})
                  <span className="hidden rounded-full bg-white/20 px-2 py-0.5 text-[10px] sm:inline">
                    SEG.ID
                  </span>
                </button>
              </div>

              <div className="text-xs text-slate-500">
                {catalogTab === "interno" ? (
                  isSegIdUser ? (
                    <span className="inline-flex items-center gap-1 font-semibold text-violet-700">
                      <ShieldCheck className="h-4 w-4" /> Acesso SEG.ID liberado para sistemas internos
                    </span>
                  ) : (
                    <button
                      type="button"
                      onClick={() => openAuthModal("segid")}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-violet-50 px-3 py-1.5 font-semibold text-violet-800 hover:bg-violet-100"
                    >
                      <Lock className="h-3.5 w-3.5" /> Entrar via SEG.ID para liberar internos →
                    </button>
                  )
                ) : isSegIdUser ? (
                  <span className="inline-flex items-center gap-1 font-medium text-amber-700">
                    <Lock className="h-3.5 w-3.5" /> Sessão SEG.ID ativa (exclusiva para sistemas internos)
                  </span>
                ) : (
                  <span>Acesso aberto a cidadãos com Google (Gmail), Apple ou conta cadastrada</span>
                )}
              </div>
            </div>

            {/* Systems Store Grid */}
            {filteredSystems.length === 0 ? (
              <div className="rounded-3xl border border-dashed border-slate-300 bg-white py-14 text-center">
                <p className="text-sm font-semibold text-slate-700">
                  {catalogTab === "interno"
                    ? "Nenhum sistema marcado como 'Uso Interno do Órgão (SEG.ID)' encontrado ainda."
                    : "Nenhum sistema de uso externo encontrado com os filtros atuais."}
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  {catalogTab === "interno"
                    ? "No painel de gestão, edite um sistema e marque o campo 'Tipo de Uso' como Uso Interno do Órgão (SEG.ID) para exibi-lo aqui."
                    : "Tente limpar a busca ou trocar de aba."}
                </p>
              </div>
            ) : (
              <div className="grid gap-5 md:grid-cols-2">
                {filteredSystems.map((sys) => (
                  <div
                    key={sys.id}
                    onClick={() => navigateToSystem(sys.slug)}
                    className={`group flex cursor-pointer flex-col justify-between rounded-3xl border bg-white p-6 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md ${
                      sys.access_scope === "interno"
                        ? "border-violet-200 hover:border-violet-400"
                        : "border-slate-200 hover:border-indigo-300"
                    }`}
                  >
                    <div>
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex items-center gap-3.5">
                          <div
                            className={`flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl text-lg font-extrabold text-white shadow-md ${
                              sys.access_scope === "interno"
                                ? "bg-gradient-to-br from-violet-700 to-indigo-600"
                                : "bg-gradient-to-br from-indigo-600 to-cyan-500"
                            }`}
                          >
                            {sys.name.slice(0, 2).toUpperCase()}
                          </div>
                          <div>
                            <div className="flex flex-wrap items-center gap-1.5">
                              <h2 className="text-lg font-bold text-slate-900 group-hover:text-indigo-700">
                                {sys.name}
                              </h2>
                              <span
                                className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                                  sys.access_scope === "interno"
                                    ? "bg-violet-100 text-violet-800"
                                    : "bg-sky-100 text-sky-800"
                                }`}
                              >
                                {sys.access_scope === "interno" ? "SEG.ID" : "Externo"}
                              </span>
                              {sys.has_official_app_stores && (
                                <span className="inline-flex items-center gap-0.5 rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-emerald-900">
                                  <Smartphone className="h-2.5 w-2.5" /> App nas Lojas
                                </span>
                              )}
                            </div>
                            <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                              <span className="font-semibold text-indigo-700">{sys.citizen_area}</span>
                              <span>•</span>
                              <span>{sys.organization_type}</span>
                              {sys.state_uf && (
                                <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-bold text-emerald-700">
                                  {sys.state_uf}
                                </span>
                              )}
                            </div>
                          </div>
                        </div>

                        <div className="shrink-0 rounded-2xl border border-amber-200 bg-amber-50 px-3 py-1.5 text-center">
                          <div className="flex items-center justify-center gap-1 text-base font-extrabold text-slate-900">
                            {sys.total_evaluations > 0 || sys.official_store_stars
                              ? sys.stars.toFixed(1).replace(".", ",")
                              : "—"}
                            <Star className="h-4 w-4 fill-amber-400 text-amber-400" />
                          </div>
                          <div className="text-[10px] font-semibold text-amber-900">
                            {sys.total_evaluations.toLocaleString("pt-BR")} aval.
                          </div>
                        </div>
                      </div>

                      <p className="mt-4 line-clamp-3 text-sm leading-relaxed text-slate-600">
                        {sys.description}
                      </p>
                    </div>

                    <div className="mt-5 flex items-center justify-between border-t border-slate-100 pt-4">
                      <div className="flex items-center gap-2 text-xs text-slate-500">
                        <StarRow stars={sys.stars} size="sm" />
                        <span>
                          {sys.has_official_app_stores
                            ? `(${sys.citizen_reviews_count} reviews nas lojas)`
                            : `(${sys.citizen_reviews_count} na loja)`}
                        </span>
                      </div>
                      {sys.has_official_app_stores ? (
                        <span className="inline-flex items-center gap-1 rounded-xl bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white group-hover:bg-emerald-700">
                          Ver nota &amp; abrir lojas →
                        </span>
                      ) : sys.locked ? (
                        <span className="inline-flex items-center gap-1 rounded-xl bg-violet-100 px-3 py-1.5 text-xs font-bold text-violet-900">
                          <Lock className="h-3.5 w-3.5" />
                          {sys.access_scope === "interno" ? "Requer SEG.ID" : "Conta Cidadão"}
                        </span>
                      ) : (
                        <span className="rounded-xl bg-indigo-600 px-3.5 py-1.5 text-xs font-semibold text-white group-hover:bg-indigo-700">
                          Avaliar / Ver comentários →
                        </span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </main>

      {/* ================= CITIZEN AUTH MODAL (Google, Apple, E-mail/Senha) ================= */}
      {authModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4 backdrop-blur-sm"
          onClick={() => setAuthModalOpen(false)}
        >
          <div
            className="w-full max-w-md rounded-3xl bg-white p-6 shadow-2xl sm:p-7"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-4 flex items-start justify-between gap-2">
              <div>
                <h2 className="text-lg font-extrabold text-slate-900">
                  {authChannel === "segid" ? "Acesso Institucional — SEG.ID" : "Entrar como Cidadão"}
                </h2>
                <p className="mt-0.5 text-xs text-slate-500">
                  {authChannel === "segid"
                    ? "Exclusivo para servidores avaliarem sistemas de uso interno do órgão."
                    : "Use Google (Gmail), Apple ou e-mail para avaliar sistemas de uso externo."}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setAuthModalOpen(false)}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {/* Channel Switcher: Cidadão (Externos) vs SEG.ID (Internos) */}
            <div className="mb-5 grid grid-cols-2 gap-1.5 rounded-2xl bg-slate-100 p-1 text-xs font-bold">
              <button
                type="button"
                onClick={() => {
                  setAuthChannel("cidadao");
                  setAuthError(null);
                }}
                className={`inline-flex items-center justify-center gap-1.5 rounded-xl py-2 transition ${
                  authChannel === "cidadao"
                    ? "bg-indigo-600 text-white shadow-sm"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <Globe className="h-3.5 w-3.5" /> Cidadão (Externos)
              </button>
              <button
                type="button"
                onClick={() => {
                  setAuthChannel("segid");
                  setAuthError(null);
                }}
                className={`inline-flex items-center justify-center gap-1.5 rounded-xl py-2 transition ${
                  authChannel === "segid"
                    ? "bg-violet-700 text-white shadow-sm"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <Building2 className="h-3.5 w-3.5" /> SEG.ID (Internos)
              </button>
            </div>

            {authChannel === "segid" ? (
              <div className="space-y-4">
                <div className="rounded-2xl border border-violet-200 bg-violet-50/70 p-3.5 text-xs text-violet-950">
                  <div className="flex items-center gap-1.5 font-bold text-violet-900">
                    <KeyRound className="h-4 w-4 text-violet-700" />
                    Autenticação Corporativa SEG.ID
                  </div>
                  <p className="mt-1 leading-relaxed text-violet-900/80">
                    {config?.segid_mode === "oidc"
                      ? "Conectado ao provedor corporativo SEG.ID (SSO OIDC)."
                      : "Modo inicial (homologação) pronto para integração com o SSO OIDC do SEG.ID. Entre com seu e-mail institucional ou matrícula/MASP para acessar os sistemas internos."}
                  </p>
                </div>

                <div className="grid grid-cols-2 rounded-xl bg-slate-100 p-1 text-xs font-semibold">
                  <button
                    type="button"
                    onClick={() => {
                      setSegIdMode("login");
                      setAuthError(null);
                    }}
                    className={`rounded-lg py-1.5 transition ${
                      segIdMode === "login" ? "bg-white text-violet-800 shadow-sm" : "text-slate-600"
                    }`}
                  >
                    Entrar com SEG.ID
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setSegIdMode("register");
                      setAuthError(null);
                    }}
                    className={`rounded-lg py-1.5 transition ${
                      segIdMode === "register" ? "bg-white text-violet-800 shadow-sm" : "text-slate-600"
                    }`}
                  >
                    Primeiro acesso SEG.ID
                  </button>
                </div>

                <form onSubmit={handleSegIdAuth} className="space-y-3">
                  {segIdMode === "register" && (
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-700">
                        Nome do Servidor / Colaborador
                      </label>
                      <input
                        required
                        minLength={2}
                        value={segIdName}
                        onChange={(e) => setSegIdName(e.target.value)}
                        placeholder="Ex.: Ana Paula (SEE-MG)"
                        className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-violet-600 focus:outline-none"
                      />
                    </div>
                  )}

                  <div>
                    <label className="mb-1 block text-xs font-semibold text-slate-700">
                      E-mail institucional ou Matrícula / MASP (SEG.ID)
                    </label>
                    <input
                      required
                      minLength={3}
                      value={segIdIdentifier}
                      onChange={(e) => setSegIdIdentifier(e.target.value)}
                      placeholder="Ex.: nome@orgao.mg.gov.br ou MASP123456"
                      className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-violet-600 focus:outline-none"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-semibold text-slate-700">Senha SEG.ID</label>
                    <input
                      required
                      type="password"
                      minLength={4}
                      value={segIdPassword}
                      onChange={(e) => setSegIdPassword(e.target.value)}
                      placeholder="Digite sua senha"
                      className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-violet-600 focus:outline-none"
                    />
                  </div>

                  {authError && (
                    <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700">
                      {authError}
                    </div>
                  )}

                  <button
                    type="submit"
                    disabled={authBusy}
                    className="flex w-full items-center justify-center gap-2 rounded-xl bg-violet-700 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-violet-800 disabled:opacity-60"
                  >
                    {authBusy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Building2 className="h-4 w-4" />}
                    {segIdMode === "register" ? "Cadastrar e Entrar via SEG.ID" : "Entrar via SEG.ID"}
                  </button>
                </form>
              </div>
            ) : (
              <>
                {/* Social Login Buttons (Cidadão / Sistemas Externos) */}
                <div className="space-y-2.5">
                  {config?.google_client_id && (
                    <div className="flex justify-center">
                      <div ref={googleBtnRef} />
                    </div>
                  )}

                  <button
                    type="button"
                    onClick={handleAppleSignIn}
                    disabled={authBusy}
                    className="flex w-full items-center justify-center gap-2 rounded-full bg-slate-950 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-slate-800 disabled:opacity-60"
                  >
                    <svg className="h-4 w-4 fill-current" viewBox="0 0 24 24" aria-hidden="true">
                      <path d="M16.365 1.43c0 1.14-.493 2.27-1.177 3.08-.744.9-1.99 1.57-2.987 1.57-.12 0-.23-.02-.3-.03-.01-.06-.04-.22-.04-.39 0-1.15.572-2.27 1.206-2.98.804-.94 2.142-1.64 3.248-1.68.03.13.05.28.05.43zm4.565 15.71c-.03.07-.463 1.58-1.518 3.12-.945 1.34-1.94 2.71-3.43 2.71-1.517 0-1.9-.88-3.63-.88-1.698 0-2.302.91-3.67.91-1.377 0-2.332-1.26-3.428-2.8-1.287-1.82-2.323-4.63-2.323-7.28 0-4.28 2.797-6.55 5.552-6.55 1.448 0 2.675.95 3.6.95.865 0 2.222-1.01 3.902-1.01.613 0 2.886.06 4.374 2.19-.13.09-2.383 1.37-2.383 4.19 0 3.26 2.854 4.42 2.955 4.45z" />
                    </svg>
                    Continuar com Apple
                  </button>
                </div>

                <div className="relative my-5">
                  <div className="absolute inset-0 flex items-center">
                    <div className="w-full border-t border-slate-200" />
                  </div>
                  <div className="relative flex justify-center text-[11px] uppercase">
                    <span className="bg-white px-2.5 font-semibold text-slate-400">ou com e-mail e senha</span>
                  </div>
                </div>

                {/* Mode Switcher */}
                <div className="mb-4 grid grid-cols-2 rounded-xl bg-slate-100 p-1 text-xs font-semibold">
                  <button
                    type="button"
                    onClick={() => {
                      setAuthMode("login");
                      setAuthError(null);
                    }}
                    className={`rounded-lg py-1.5 transition ${
                      authMode === "login" ? "bg-white text-indigo-700 shadow-sm" : "text-slate-600"
                    }`}
                  >
                    Já tenho conta
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setAuthMode("register");
                      setAuthError(null);
                    }}
                    className={`rounded-lg py-1.5 transition ${
                      authMode === "register" ? "bg-white text-indigo-700 shadow-sm" : "text-slate-600"
                    }`}
                  >
                    Criar conta grátis
                  </button>
                </div>

                <form onSubmit={handleLocalAuth} className="space-y-3">
                  {authMode === "register" && (
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-700">Seu nome</label>
                      <div className="relative">
                        <User className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                        <input
                          required
                          minLength={2}
                          value={authName}
                          onChange={(e) => setAuthName(e.target.value)}
                          placeholder="Ex.: Maria Silva"
                          className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-indigo-500 focus:outline-none"
                        />
                      </div>
                    </div>
                  )}

                  <div>
                    <label className="mb-1 block text-xs font-semibold text-slate-700">E-mail</label>
                    <div className="relative">
                      <Mail className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                      <input
                        required
                        type="email"
                        value={authEmail}
                        onChange={(e) => setAuthEmail(e.target.value)}
                        placeholder="voce@exemplo.com"
                        className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-indigo-500 focus:outline-none"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-semibold text-slate-700">Senha</label>
                    <input
                      required
                      type="password"
                      minLength={authMode === "register" ? 6 : 1}
                      value={authPassword}
                      onChange={(e) => setAuthPassword(e.target.value)}
                      placeholder={authMode === "register" ? "Mínimo de 6 caracteres" : "Sua senha"}
                      className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                    />
                  </div>

                  {authError && (
                    <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700">
                      {authError}
                    </div>
                  )}

                  <button
                    type="submit"
                    disabled={authBusy}
                    className="flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-indigo-700 disabled:opacity-60"
                  >
                    {authBusy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                    {authMode === "register" ? "Criar Conta e Entrar" : "Entrar com E-mail"}
                  </button>
                </form>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
