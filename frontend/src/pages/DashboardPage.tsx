import { useState } from "react";
import {
  Activity,
  AlertTriangle,
  Award,
  Calendar,
  ExternalLink,
  Globe,
  Layers,
  Loader2,
  MapPin,
  Radar,
  RefreshCw,
  Scale,
  Store,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type {
  AwardOpportunity,
  Mention,
  MonitoredSystem,
  ProjectStarRating,
  SentimentOverview,
} from "../types";
import { SentimentBadge } from "../components/SentimentBadge";
import { MatchScoreBadge } from "../components/MatchScoreBadge";
import { AwardsWorldMap } from "../components/AwardsWorldMap";
import { MentionDetailModal } from "../components/MentionDetailModal";
import { StarRatingCard, StarRow } from "../components/StarRatingCard";
import type { NavTab } from "../components/Layout";
import { buildFallbackSearchUrl, getDisplayHost, normalizeExternalUrl } from "../utils/links";

interface Props {
  systems: MonitoredSystem[];
  selectedProject: MonitoredSystem | null;
  sourceScope: "external" | "store";
  onChangeSourceScope: (scope: "external" | "store") => void;
  overview: SentimentOverview | null;
  externalOverview: SentimentOverview | null;
  storeOverview: SentimentOverview | null;
  mentions: Mention[];
  awards: AwardOpportunity[];
  starRatings: ProjectStarRating[];
  externalStarRatings: ProjectStarRating[];
  storeStarRatings: ProjectStarRating[];
  refreshingStarSystemId: number | null;
  isAdmin?: boolean;
  onRefreshStarRating: (systemId: number) => Promise<void>;
  onSelectProject: (systemId: number) => void;
  onOpenSentimentFilter?: (systemId: number, sentiment: "positivo" | "negativo") => void;
  onRunSentimentAll: () => Promise<void>;
  onRunAwardsAll: () => Promise<void>;
  onNavigate: (tab: NavTab) => void;
}

export function DashboardPage({
  systems,
  selectedProject,
  sourceScope,
  onChangeSourceScope,
  overview,
  externalOverview,
  storeOverview,
  mentions,
  awards,
  starRatings,
  externalStarRatings,
  storeStarRatings,
  refreshingStarSystemId,
  isAdmin = false,
  onRefreshStarRating,
  onSelectProject,
  onOpenSentimentFilter,
  onRunSentimentAll,
  onRunAwardsAll,
  onNavigate,
}: Props) {
  const [runningSentiment, setRunningSentiment] = useState(false);
  const [runningAwards, setRunningAwards] = useState(false);
  const [selectedMention, setSelectedMention] = useState<Mention | null>(null);
  const isStoreScope = sourceScope === "store";

  const openEligibleAwards = awards.filter(
    (a) =>
      a.is_open_for_application &&
      a.award_status !== "encerrado" &&
      (a.days_remaining === null || a.days_remaining >= 15)
  );
  const highMatchAwards = openEligibleAwards.filter((a) => a.match_score >= 78);
  const crisisMentions = mentions.filter((m) => m.is_crisis_signal);

  const handleSentiment = async () => {
    setRunningSentiment(true);
    try {
      await onRunSentimentAll();
    } finally {
      setRunningSentiment(false);
    }
  };

  const handleAwards = async () => {
    setRunningAwards(true);
    try {
      await onRunAwardsAll();
    } finally {
      setRunningAwards(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-2xl font-bold tracking-tight text-slate-900">
            {selectedProject ? `Visão do Projeto — ${selectedProject.name}` : "Central de Monitoramento & Premiações"}
          </h2>
          <p className="text-sm text-slate-500">
            {selectedProject
              ? `${selectedProject.citizen_area} • ${selectedProject.organization_type}${
                  selectedProject.state_uf ? ` • ${selectedProject.municipality ? `${selectedProject.municipality}/` : ""}${selectedProject.state_uf}` : ""
                } — sentimento, alertas e premiações abertas deste projeto.`
              : "Sentimento dos cidadãos na internet/redes sociais e radar semanal mundial de prêmios GovTech/CivicTech."}
          </p>
        </div>

        {isAdmin && (
          <div className="flex flex-wrap gap-2.5">
            <button
              onClick={handleSentiment}
              disabled={runningSentiment}
              className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 shadow-sm hover:bg-slate-50 disabled:opacity-50"
            >
              {runningSentiment ? (
                <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
              ) : (
                <RefreshCw className="h-4 w-4 text-indigo-600" />
              )}
              {selectedProject ? "Varrer Sentimento do Projeto" : "Varrer Sentimento"}
            </button>

            <button
              onClick={handleAwards}
              disabled={runningAwards}
              className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-indigo-700 disabled:opacity-50"
            >
              {runningAwards ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Radar className="h-4 w-4" />
              )}
              {selectedProject ? "Buscar Prêmios do Projeto" : "Rodar Radar Mundial de Prêmios"}
            </button>
          </div>
        )}
      </div>

      {/* KPI Grid */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wide text-slate-500">
            {selectedProject ? "Menções do Projeto" : "Sistemas Monitorados"}
            <Layers className="h-4 w-4 text-indigo-500" />
          </div>
          <div className="mt-2 text-3xl font-bold text-slate-900">
            {selectedProject ? overview?.total_mentions ?? 0 : systems.length}
          </div>
          <p className="mt-1 text-xs text-slate-500">
            {selectedProject
              ? `${selectedProject.stage === "producao" ? "Em Produção" : "Iniciativa"} • ${
                  selectedProject.uses_ai === "sem_ia" ? "Sem IA" : "Com IA"
                }`
              : `${systems.filter((s) => s.uses_ai !== "sem_ia").length} com IA • ${
                  systems.filter((s) => s.uses_ai === "sem_ia").length
                } sem IA`}
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wide text-slate-500">
            Índice de Sentimento
            <Activity className="h-4 w-4 text-emerald-500" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-3xl font-bold text-slate-900">
              {overview?.sentiment_index ?? 50}
            </span>
            <span className="text-xs font-medium text-slate-400">/ 100</span>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            {overview?.positive_count ?? 0} pos • {overview?.neutral_count ?? 0} neu •{" "}
            {overview?.negative_count ?? 0} neg
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wide text-slate-500">
            Sinais de Crise
            <AlertTriangle className="h-4 w-4 text-rose-500" />
          </div>
          <div className="mt-2 text-3xl font-bold text-rose-600">{overview?.crisis_count ?? 0}</div>
          <p className="mt-1 text-xs text-slate-500">
            {crisisMentions.length > 0
              ? "Requer atenção imediata da equipe"
              : "Nenhum alerta crítico ativo"}
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wide text-slate-500">
            Premiações Abertas (≥ 15d)
            <Award className="h-4 w-4 text-amber-500" />
          </div>
          <div className="mt-2 text-3xl font-bold text-slate-900">{openEligibleAwards.length}</div>
          <p className="mt-1 text-xs text-emerald-600 font-medium">
            {highMatchAwards.length} com alta aderência (≥ 78%)
          </p>
        </div>
      </div>

      {/* Methodological Separation: Side-by-Side Comparison (Redes Sociais & Imprensa vs Loja Pública /avaliar) */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <div className="inline-flex items-center gap-1.5 rounded-full bg-slate-900 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-white">
              <Scale className="h-3 w-3 text-cyan-300" /> Análise Separada • Sem Contaminação de Amostra
            </div>
            <h3 className="mt-1.5 text-base font-bold text-slate-900">
              Redes Sociais &amp; Imprensa (Orgânico) vs. Lojas (Google Play / App Store &amp; /avaliar)
            </h3>
            <p className="mt-0.5 text-xs text-slate-500">
              Notícias, posts e comentários de redes sociais são calculados de forma 100% isolada das lojas. Projetos com aplicativo (ex.: Minha Escola MG) exibem sua nota oficial da Google Play / Apple App Store na visão de Lojas; sistemas web usam a Loja Pública (/avaliar).
            </p>
          </div>

          <div className="inline-flex shrink-0 items-center rounded-xl border border-slate-200 bg-slate-100 p-1 text-xs font-semibold">
            <button
              type="button"
              onClick={() => onChangeSourceScope("external")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 transition ${
                !isStoreScope ? "bg-indigo-600 text-white shadow-sm" : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <Globe className="h-3.5 w-3.5" />
              Focar Redes &amp; Mídia
            </button>
            <button
              type="button"
              onClick={() => onChangeSourceScope("store")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 transition ${
                isStoreScope ? "bg-cyan-600 text-white shadow-sm" : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <Store className="h-3.5 w-3.5" />
              Focar Lojas (Apps &amp; /avaliar)
            </button>
          </div>
        </div>

        {/* Consolidated 2-column summary strip */}
        <div className="mt-4 grid gap-4 md:grid-cols-2">
          <div
            className={`rounded-2xl border p-4 transition ${
              !isStoreScope
                ? "border-indigo-300 bg-indigo-50/50 ring-1 ring-indigo-200"
                : "border-slate-200 bg-slate-50/40"
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-indigo-800">
                <Globe className="h-4 w-4 text-indigo-600" />
                Visão 1 — Redes Sociais &amp; Imprensa (Orgânico)
              </span>
              {!isStoreScope && (
                <span className="rounded-full bg-indigo-600 px-2 py-0.5 text-[10px] font-bold text-white">
                  Ativa nos gráficos
                </span>
              )}
            </div>
            <div className="mt-2.5 flex flex-wrap items-baseline gap-4">
              <div>
                <span className="text-3xl font-extrabold text-slate-900">
                  {externalOverview?.sentiment_index ?? 50}
                </span>
                <span className="text-xs text-slate-500"> / 100</span>
              </div>
              <div className="text-xs text-slate-600">
                <strong>{externalOverview?.total_mentions ?? 0}</strong> menções públicas (
                <span className="font-semibold text-emerald-700">{externalOverview?.positive_count ?? 0} pos</span> •{" "}
                <span>{externalOverview?.neutral_count ?? 0} neu</span> •{" "}
                <span className="font-semibold text-rose-700">{externalOverview?.negative_count ?? 0} neg</span>)
              </div>
            </div>
            <p className="mt-1.5 text-[11px] text-slate-500">
              Notícias, Instagram, Facebook, YouTube, X, Reddit e web — 100% isolado de comentários das lojas (/avaliar, Google Play e App Store).
            </p>
          </div>

          <div
            className={`rounded-2xl border p-4 transition ${
              isStoreScope
                ? "border-cyan-300 bg-cyan-50/50 ring-1 ring-cyan-200"
                : "border-slate-200 bg-slate-50/40"
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-cyan-900">
                <Store className="h-4 w-4 text-cyan-600" />
                Visão 2 — Lojas (Google Play / App Store &amp; /avaliar)
              </span>
              <div className="flex items-center gap-1.5">
                {isStoreScope && (
                  <span className="rounded-full bg-cyan-600 px-2 py-0.5 text-[10px] font-bold text-white">
                    Ativa nos gráficos
                  </span>
                )}
                <button
                  type="button"
                  onClick={() => onNavigate("reviews")}
                  className="rounded-lg border border-cyan-300 bg-white px-2 py-0.5 text-[10px] font-bold text-cyan-800 hover:bg-cyan-50"
                >
                  Responder /avaliar →
                </button>
              </div>
            </div>
            <div className="mt-2.5 flex flex-wrap items-baseline gap-4">
              <div>
                <span className="text-3xl font-extrabold text-slate-900">
                  {storeOverview && storeOverview.total_mentions > 0 ? storeOverview.sentiment_index : "—"}
                </span>
                {storeOverview && storeOverview.total_mentions > 0 && (
                  <span className="text-xs text-slate-500"> / 100</span>
                )}
              </div>
              <div className="text-xs text-slate-600">
                <strong>{storeOverview?.total_mentions ?? 0}</strong> comentário(s) de loja analisado(s) (
                <span className="font-semibold text-emerald-700">{storeOverview?.positive_count ?? 0} pos</span> •{" "}
                <span>{storeOverview?.neutral_count ?? 0} neu</span> •{" "}
                <span className="font-semibold text-rose-700">{storeOverview?.negative_count ?? 0} neg</span>)
              </div>
            </div>
            <p className="mt-1.5 text-[11px] text-slate-500">
              Nota oficial da Google Play / Apple App Store para projetos com app + avaliações diretas no portal /avaliar para sistemas web.
            </p>
          </div>
        </div>

        {/* Per-Project Side-by-Side Star & Gap Matrix */}
        {systems.length > 0 && (
          <div className="mt-4 space-y-2.5">
            {(selectedProject ? [selectedProject] : systems).map((sys) => {
              const ext = externalStarRatings.find((r) => r.system_id === sys.id);
              const sto = storeStarRatings.find((r) => r.system_id === sys.id);
              const stoHasScore = Boolean(
                sto &&
                  (sto.total_mentions > 0 ||
                    (sto.official_store_stars !== null && sto.official_store_stars !== undefined))
              );
              const hasBoth = Boolean(ext && ext.total_mentions > 0 && stoHasScore);
              const gap = hasBoth ? Number((sto!.stars - ext!.stars).toFixed(1)) : null;
              const isOfficialApp = Boolean(sto?.has_official_app_stores);
              const storeCountDisplay = isOfficialApp && (sto?.official_store_ratings_count ?? 0) > 0
                ? `${(sto?.official_store_ratings_count ?? 0).toLocaleString("pt-BR")} aval.`
                : `${sto?.total_mentions ?? 0} aval.`;
              return (
                <div
                  key={sys.id}
                  className="grid items-center gap-3 rounded-xl border border-slate-200 bg-slate-50/60 p-3.5 md:grid-cols-12"
                >
                  <div className="md:col-span-3">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-sm font-bold text-slate-900">{sys.name}</span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                          sys.access_scope === "interno"
                            ? "bg-violet-100 text-violet-800"
                            : "bg-sky-100 text-sky-800"
                        }`}
                      >
                        {sys.access_scope === "interno" ? "Interno • SEG.ID" : "Externo • Cidadão"}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-500">{sys.citizen_area}</div>
                  </div>

                  <div className="flex items-center justify-between gap-2 rounded-lg border border-indigo-100 bg-white px-3 py-2 md:col-span-4">
                    <div>
                      <div className="text-[10px] font-bold uppercase text-indigo-700">Redes Sociais &amp; Mídia</div>
                      <div className="mt-0.5 flex items-center gap-1.5">
                        <span className="text-base font-extrabold text-slate-900">
                          {ext && ext.total_mentions > 0 ? `${ext.stars.toFixed(1).replace(".", ",")}★` : "—"}
                        </span>
                        {ext && ext.total_mentions > 0 && <StarRow stars={ext.stars} size="sm" />}
                      </div>
                    </div>
                    <span className="text-[11px] font-medium text-slate-500">
                      {ext?.total_mentions ?? 0} menções
                    </span>
                  </div>

                  <div
                    className={`flex items-center justify-between gap-2 rounded-lg border bg-white px-3 py-2 md:col-span-4 ${
                      isOfficialApp ? "border-emerald-200" : "border-cyan-100"
                    }`}
                  >
                    <div>
                      <div
                        className={`text-[10px] font-bold uppercase ${
                          isOfficialApp ? "text-emerald-800" : "text-cyan-800"
                        }`}
                      >
                        {isOfficialApp ? "Lojas Oficiais (Play / App Store)" : "Loja Pública (/avaliar)"}
                      </div>
                      <div className="mt-0.5 flex items-center gap-1.5">
                        <span className="text-base font-extrabold text-slate-900">
                          {stoHasScore ? `${sto!.stars.toFixed(1).replace(".", ",")}★` : "—"}
                        </span>
                        {stoHasScore && <StarRow stars={sto!.stars} size="sm" />}
                      </div>
                    </div>
                    <span className="text-[11px] font-medium text-slate-500">{storeCountDisplay}</span>
                  </div>

                  <div className="flex items-center justify-end md:col-span-1">
                    {gap !== null ? (
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                          Math.abs(gap) >= 0.8
                            ? "bg-amber-100 text-amber-900"
                            : "bg-emerald-100 text-emerald-800"
                        }`}
                        title="Diferença (Lojas menos Redes Sociais). Diferenças grandes indicam divergência entre a nota nas lojas e a percepção nas redes/imprensa."
                      >
                        Δ {gap > 0 ? `+${gap.toFixed(1).replace(".", ",")}` : gap.toFixed(1).replace(".", ",")}★
                      </span>
                    ) : (
                      <span className="text-[10px] text-slate-400">Sem par</span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* App-Store / Google Play Style 5-Star Reputation Ratings per Project (Scoped!) */}
      {starRatings.length > 0 && (
        <section className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-base font-bold text-slate-900">
                {selectedProject
                  ? `Avaliação por Estrelas (${isStoreScope ? "Lojas" : "Redes Sociais & Imprensa"}) — ${selectedProject.name}`
                  : isStoreScope
                  ? "Avaliação por Estrelas — Visão Lojas (Google Play / App Store & /avaliar)"
                  : "Avaliação por Estrelas — Visão Redes Sociais & Imprensa"}
              </h3>
              <p className="text-xs text-slate-500">
                {isStoreScope
                  ? "Nota oficial da Google Play / Apple App Store para projetos com aplicativo + nota direta dos usuários na loja /avaliar para sistemas web."
                  : "Nota de 1 a 5 estrelas calculada exclusivamente sobre notícias, posts e comentários espontâneos nas redes sociais (100% sem dados das lojas)."}
              </p>
            </div>
          </div>

          <div className={starRatings.length === 1 ? "grid gap-4" : "grid gap-5 lg:grid-cols-2"}>
            {starRatings.map((rating) => (
              <StarRatingCard
                key={rating.system_id}
                rating={rating}
                refreshing={refreshingStarSystemId === rating.system_id}
                onRefresh={isAdmin ? onRefreshStarRating : undefined}
                onSelectProject={!selectedProject ? onSelectProject : undefined}
                onFilterSentiment={onOpenSentimentFilter}
              />
            ))}
          </div>
        </section>
      )}

      {/* Charts Row */}
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-2">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                {isStoreScope
                  ? "Evolução do Sentimento — Loja Pública (/avaliar)"
                  : "Evolução do Sentimento — Redes Sociais & Imprensa"}
              </h3>
              <p className="text-xs text-slate-500">
                {isStoreScope
                  ? "Volume diário de avaliações diretas de usuários por polaridade"
                  : "Volume diário de menções orgânicas externas por polaridade"}
              </p>
            </div>
            <div className="flex items-center gap-3">
              <button
                onClick={() => onNavigate("temporal")}
                className="rounded-lg bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
              >
                Análise Temporal (7d–1a) →
              </button>
              <button
                onClick={() => onNavigate("sentiment")}
                className="text-xs font-semibold text-indigo-600 hover:underline"
              >
                Ver todas →
              </button>
            </div>
          </div>

          <div className="h-64">
            {overview && overview.trend.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={overview.trend}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} stroke="#94a3b8" />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} stroke="#94a3b8" />
                  <Tooltip />
                  <Area type="monotone" dataKey="positivo" stackId="1" stroke="#10b981" fill="#a7f3d0" name="Positivo" />
                  <Area type="monotone" dataKey="neutro" stackId="1" stroke="#64748b" fill="#cbd5e1" name="Neutro" />
                  <Area type="monotone" dataKey="negativo" stackId="1" stroke="#f43f5e" fill="#fecdd3" name="Negativo" />
                </AreaChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center text-sm text-slate-400">
                Execute uma varredura de sentimento para popular o gráfico temporal.
              </div>
            )}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <h3 className="text-sm font-bold text-slate-900">Menções por Canal / Rede</h3>
          <p className="mb-4 text-xs text-slate-500">Onde os cidadãos mais falam dos seus sistemas</p>
          <div className="h-64">
            {overview && overview.by_platform.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={overview.by_platform} layout="vertical" margin={{ left: 10 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} stroke="#94a3b8" />
                  <YAxis dataKey="platform" type="category" width={85} tick={{ fontSize: 11 }} stroke="#475569" />
                  <Tooltip />
                  <Bar dataKey="count" fill="#4f46e5" radius={[0, 6, 6, 0]} name="Menções" />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center text-sm text-slate-400">
                Sem dados de canais ainda.
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Bottom Panels */}
      <div className="grid gap-6 lg:grid-cols-2">
        {/* Recent mentions & crises */}
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-4 flex items-center justify-between">
            <h3 className="text-sm font-bold text-slate-900">
              {isStoreScope ? "Últimas Avaliações da Loja (/avaliar)" : "Últimas Menções (Redes Sociais & Mídia)"}
            </h3>
            <button
              onClick={() => onNavigate(isStoreScope ? "reviews" : "sentiment")}
              className="text-xs font-semibold text-indigo-600 hover:underline"
            >
              {isStoreScope ? "Ver e responder loja →" : "Abrir feed completo →"}
            </button>
          </div>
          <div className="space-y-3">
            {mentions.slice(0, 5).map((m) => {
              const directUrl = normalizeExternalUrl(m.url);
              const targetUrl = directUrl || buildFallbackSearchUrl(`${m.system_name} ${m.title}`);
              const host = getDisplayHost(m.url);
              const isDemo = m.source_connector === "seed";
              return (
                <div
                  key={m.id}
                  className={`rounded-xl border p-3.5 ${
                    m.is_crisis_signal ? "border-rose-200 bg-rose-50/40" : "border-slate-200 bg-slate-50/40"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="rounded-md bg-slate-200/80 px-2 py-0.5 font-semibold uppercase text-slate-700">
                        {m.platform}
                      </span>
                      <span className="font-semibold text-slate-800">{m.system_name}</span>
                      {isDemo && (
                        <span className="rounded-full bg-slate-200 px-2 py-0.5 text-[10px] font-medium text-slate-600">
                          Exemplo
                        </span>
                      )}
                      {m.is_crisis_signal && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-rose-600 px-2 py-0.5 text-[10px] font-bold text-white">
                          <AlertTriangle className="h-3 w-3" /> CRISE
                        </span>
                      )}
                    </div>
                    <SentimentBadge sentiment={m.sentiment} score={m.sentiment_score} />
                  </div>
                  <button
                    type="button"
                    onClick={() => setSelectedMention(m)}
                    className="mt-2 block text-left text-sm font-semibold text-slate-900 hover:text-indigo-700 hover:underline"
                  >
                    {m.content_type === "comment" ? `“${m.content || m.title}”` : m.summary || m.title}
                  </button>
                  <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
                    <span>
                      {m.author || m.source_connector}
                      {host && <span className="ml-1.5 font-mono text-[11px] text-slate-400">({host})</span>}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => setSelectedMention(m)}
                        className="rounded-lg bg-indigo-600 px-2.5 py-1 font-semibold text-white hover:bg-indigo-700"
                      >
                        Ler texto
                      </button>
                      <a
                        href={targetUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 rounded-lg bg-indigo-50 px-2.5 py-1 font-semibold text-indigo-700 hover:bg-indigo-100"
                      >
                        Origem <ExternalLink className="h-3 w-3" />
                      </a>
                    </div>
                  </div>
                </div>
              );
            })}
            {mentions.length === 0 && (
              <p className="py-8 text-center text-sm text-slate-400">Nenhuma menção registrada ainda.</p>
            )}
          </div>
        </div>

        {/* Top recommended awards (ONLY open with >= 15 days left) */}
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-4 flex items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                Top Premiações Mundiais Recomendadas
              </h3>
              <p className="text-[11px] text-slate-500">
                Exibindo apenas editais abertos com prazo ≥ 15 dias para inscrição
              </p>
            </div>
            <button
              onClick={() => onNavigate("awards")}
              className="text-xs font-semibold text-indigo-600 hover:underline"
            >
              Ver todas ({openEligibleAwards.length}) →
            </button>
          </div>
          <div className="space-y-3">
            {openEligibleAwards.slice(0, 6).map((a) => {
              const directUrl = normalizeExternalUrl(a.official_url);
              const targetUrl = directUrl || buildFallbackSearchUrl(`${a.title} ${a.organizer}`);
              return (
                <div key={a.id} className="rounded-xl border border-slate-200 bg-slate-50/40 p-3.5">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <a
                        href={targetUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="text-sm font-bold text-slate-900 hover:text-indigo-700 hover:underline"
                      >
                        {a.title}
                      </a>
                      <p className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                        <span>{a.organizer}</span>
                        <span>•</span>
                        <span className="inline-flex items-center gap-1 font-medium text-emerald-700">
                          <MapPin className="h-3 w-3" />
                          {a.city ? `${a.city}, ${a.country}` : a.country_region}
                        </span>
                      </p>
                    </div>
                    <MatchScoreBadge score={a.match_score} />
                  </div>
                  <div className="mt-2 flex flex-wrap gap-1.5 text-[11px]">
                    <span className="rounded-md bg-indigo-50 px-2 py-0.5 font-semibold text-indigo-700">
                      Para: {a.system_name}
                    </span>
                    <span className="rounded-md bg-slate-200/70 px-2 py-0.5 text-slate-700">
                      IA: {a.ai_requirement === "ambos" ? "Com ou sem IA" : a.ai_requirement === "com_ia" ? "Exige IA" : "Sem IA"}
                    </span>
                    <span className="rounded-md bg-slate-200/70 px-2 py-0.5 text-slate-700">
                      Estágio: {a.stage_eligibility === "ambos" ? "Iniciativa ou Produção" : a.stage_eligibility}
                    </span>
                  </div>
                  <p className="mt-2 text-xs text-slate-600 line-clamp-2">{a.match_reasoning}</p>
                  <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                    <span className="inline-flex items-center gap-1 font-semibold text-emerald-700">
                      <Calendar className="h-3.5 w-3.5" />
                      {a.days_remaining !== null
                        ? `Faltam ${a.days_remaining} dias (${a.deadline_date})`
                        : a.deadline}
                    </span>
                    <a
                      href={targetUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1 font-semibold text-white hover:bg-slate-800"
                    >
                      Acessar edital <ExternalLink className="h-3 w-3" />
                    </a>
                  </div>
                </div>
              );
            })}
            {openEligibleAwards.length === 0 && (
              <p className="py-8 text-center text-sm text-slate-400">
                Nenhuma premiação com prazo ≥ 15 dias disponível. Rode o Radar Mundial de Prêmios.
              </p>
            )}
          </div>
        </div>
      </div>

      {/* Interactive World Map on Dashboard */}
      {openEligibleAwards.length > 0 && (
        <AwardsWorldMap awards={openEligibleAwards} heightClass="h-[420px]" />
      )}

      {selectedMention && (
        <MentionDetailModal
          mention={selectedMention}
          parentPost={
            selectedMention.content_type === "comment" && selectedMention.parent_post_url
              ? mentions.find(
                  (p) =>
                    p.id !== selectedMention.id &&
                    p.content_type !== "comment" &&
                    (p.url === selectedMention.parent_post_url ||
                      p.parent_post_url === selectedMention.parent_post_url)
                ) || null
              : null
          }
          onClose={() => setSelectedMention(null)}
        />
      )}
    </div>
  );
}
