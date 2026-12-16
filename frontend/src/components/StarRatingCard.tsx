import { Globe, Megaphone, RefreshCw, Scale, Smartphone, Sparkles, Star, Store, ThumbsDown, ThumbsUp, Newspaper, MessageSquare } from "lucide-react";
import type { ProjectStarRating } from "../types";

export function StarRow({
  stars,
  size = "md",
}: {
  stars: number;
  size?: "sm" | "md" | "lg";
}) {
  const iconCls = size === "lg" ? "h-5 w-5" : size === "sm" ? "h-3.5 w-3.5" : "h-4 w-4";
  return (
    <div className="inline-flex items-center gap-0.5" aria-label={`${stars.toFixed(1)} de 5 estrelas`}>
      {[1, 2, 3, 4, 5].map((idx) => {
        const fillPct = Math.max(0, Math.min(100, (stars - (idx - 1)) * 100));
        return (
          <span key={idx} className="relative inline-block">
            <Star className={`${iconCls} text-slate-200 fill-slate-200`} />
            {fillPct > 0 && (
              <span
                className="absolute inset-0 overflow-hidden"
                style={{ width: `${fillPct}%` }}
              >
                <Star className={`${iconCls} text-amber-400 fill-amber-400`} />
              </span>
            )}
          </span>
        );
      })}
    </div>
  );
}

interface Props {
  rating: ProjectStarRating;
  compact?: boolean;
  refreshing?: boolean;
  onRefresh?: (systemId: number) => void;
  onSelectProject?: (systemId: number) => void;
  onFilterSentiment?: (systemId: number, sentiment: "positivo" | "negativo") => void;
}

export function StarRatingCard({
  rating,
  compact = false,
  refreshing = false,
  onRefresh,
  onSelectProject,
  onFilterSentiment,
}: Props) {
  const isStore = rating.source_scope === "store";
  const isOfficialAppStore = isStore && Boolean(rating.has_official_app_stores);
  const hasScore =
    rating.total_mentions > 0 ||
    (rating.official_store_stars !== null && rating.official_store_stars !== undefined);

  const badgeTone = !hasScore
    ? "bg-slate-100 text-slate-600"
    : rating.stars >= 4.0
    ? "bg-emerald-100 text-emerald-800"
    : rating.stars >= 3.0
    ? "bg-amber-100 text-amber-800"
    : "bg-rose-100 text-rose-800";

  return (
    <div
      className={`rounded-2xl border bg-white p-5 shadow-sm transition ${
        isOfficialAppStore
          ? "border-emerald-200 hover:border-emerald-300"
          : isStore
          ? "border-cyan-200 hover:border-cyan-300"
          : "border-slate-200 hover:border-indigo-200"
      }`}
    >
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            {onSelectProject ? (
              <button
                type="button"
                onClick={() => onSelectProject(rating.system_id)}
                className="text-left text-base font-bold text-slate-900 hover:text-indigo-700 hover:underline"
              >
                {rating.system_name}
              </button>
            ) : (
              <h3 className="text-base font-bold text-slate-900">{rating.system_name}</h3>
            )}
            <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${badgeTone}`}>
              {rating.rating_label}
            </span>
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold ${
                isOfficialAppStore
                  ? "bg-emerald-100 text-emerald-900"
                  : isStore
                  ? "bg-cyan-100 text-cyan-900"
                  : "bg-indigo-100 text-indigo-800"
              }`}
            >
              {isOfficialAppStore ? (
                <>
                  <Smartphone className="h-3 w-3" /> Lojas Oficiais (Google Play / App Store)
                </>
              ) : isStore ? (
                <>
                  <Store className="h-3 w-3" /> Loja Pública (/avaliar)
                </>
              ) : (
                <>
                  <Globe className="h-3 w-3" /> Redes Sociais &amp; Imprensa
                </>
              )}
            </span>
          </div>
          <p className="mt-0.5 text-[11px] text-slate-500">
            {rating.citizen_area} •{" "}
            {isOfficialAppStore
              ? "Nota oficial acumulada nas lojas de aplicativos (Google Play / App Store) + análise dos comentários escritos"
              : isStore
              ? "Nota direta de usuários autenticados na Loja Pública (/avaliar) — isolada das redes sociais"
              : "Opinião orgânica externa (notícias, posts e comentários das redes sociais) — 100% sem influência de lojas"}
          </p>
        </div>

        <div className="flex items-center gap-2">
          <span className="inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2.5 py-0.5 text-[10px] font-semibold text-indigo-700">
            <Sparkles className="h-3 w-3" />
            {rating.analyzed_by === "lojas_oficiais"
              ? "Nota Oficial das Lojas"
              : rating.analyzed_by === "nota_direta_loja"
              ? "Média Direta dos Usuários"
              : rating.analyzed_by === "sentimento_calculado"
              ? "Cálculo de Sentimento"
              : `IA (${rating.analyzed_by})`}
          </span>
          {onRefresh && (
            <button
              type="button"
              onClick={() => onRefresh(rating.system_id)}
              disabled={refreshing}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50"
              title="Recalcular classificação por estrelas com IA"
            >
              <RefreshCw className={`h-3 w-3 ${refreshing ? "animate-spin text-indigo-600" : ""}`} />
              {refreshing ? "Avaliando..." : "Recalcular"}
            </button>
          )}
        </div>
      </div>

      {/* App Store / Google Play Core Score + 5-Bar Distribution */}
      <div className="mt-4 grid items-center gap-5 sm:grid-cols-12">
        <div className="flex flex-col items-center justify-center rounded-2xl border border-amber-100 bg-gradient-to-b from-amber-50/70 to-white px-4 py-4 text-center sm:col-span-4">
          <div className="text-5xl font-extrabold tracking-tight text-slate-900">
            {hasScore ? rating.stars.toFixed(1).replace(".", ",") : "—"}
          </div>
          <div className="mt-1.5">
            <StarRow stars={rating.stars} size="lg" />
          </div>
          <p className="mt-2 text-xs font-medium text-slate-500">
            {isOfficialAppStore && (rating.official_store_ratings_count ?? 0) > 0
              ? `${(rating.official_store_ratings_count ?? 0).toLocaleString("pt-BR")} avaliações nas lojas`
              : `${rating.total_mentions} avaliação${rating.total_mentions === 1 ? "" : "ões"}`}
          </p>
          {isOfficialAppStore && rating.total_mentions > 0 && (
            <p className="mt-0.5 text-[10px] text-slate-400">
              {rating.total_mentions} comentário(s) escrito(s) analisado(s)
            </p>
          )}
        </div>

        {/* 5..1 Horizontal Bars */}
        <div className="space-y-1.5 sm:col-span-8">
          {rating.star_distribution.map((bucket) => {
            const barColor =
              bucket.stars >= 4
                ? "bg-emerald-500"
                : bucket.stars === 3
                ? "bg-amber-400"
                : "bg-rose-500";
            return (
              <div key={bucket.stars} className="flex items-center gap-2.5 text-xs">
                <span className="flex w-7 shrink-0 items-center justify-end gap-0.5 font-bold text-slate-700">
                  {bucket.stars}
                  <Star className="h-3 w-3 fill-amber-400 text-amber-400" />
                </span>
                <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-slate-100">
                  <div
                    className={`h-full rounded-full transition-all duration-500 ${barColor}`}
                    style={{ width: `${Math.max(bucket.count > 0 ? 4 : 0, bucket.pct)}%` }}
                  />
                </div>
                <span className="w-16 shrink-0 text-right font-mono text-[11px] text-slate-500">
                  {bucket.count} ({Math.round(bucket.pct)}%)
                </span>
              </div>
            );
          })}

          {/* Channel Breakdown Split (strictly respecting source_scope) */}
          <div className="mt-2.5 flex flex-wrap gap-2 pt-1.5 text-[11px]">
            {isOfficialAppStore ? (
              <>
                {rating.google_play_stars !== null && rating.google_play_stars !== undefined && (
                  <span className="inline-flex items-center gap-1 rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-1 font-semibold text-emerald-900">
                    <Smartphone className="h-3 w-3 text-emerald-600" />
                    Google Play: {rating.google_play_stars.toFixed(1).replace(".", ",")}★
                    {(rating.google_play_ratings_count ?? 0) > 0
                      ? ` (${(rating.google_play_ratings_count ?? 0).toLocaleString("pt-BR")})`
                      : ""}
                  </span>
                )}
                {rating.apple_store_stars !== null && rating.apple_store_stars !== undefined && (
                  <span className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1 font-semibold text-white">
                    <Smartphone className="h-3 w-3 text-slate-300" />
                    App Store: {rating.apple_store_stars.toFixed(1).replace(".", ",")}★
                    {(rating.apple_store_ratings_count ?? 0) > 0
                      ? ` (${(rating.apple_store_ratings_count ?? 0).toLocaleString("pt-BR")})`
                      : ""}
                  </span>
                )}
                {rating.written_reviews_stars !== null && rating.written_reviews_stars !== undefined && (
                  <span className="inline-flex items-center gap-1 rounded-lg bg-slate-100 px-2.5 py-1 font-semibold text-slate-700">
                    <MessageSquare className="h-3 w-3 text-indigo-600" />
                    Comentários escritos: {rating.written_reviews_stars.toFixed(1).replace(".", ",")}★ ({rating.total_mentions})
                  </span>
                )}
              </>
            ) : isStore ? (
              <span className="inline-flex items-center gap-1 rounded-lg bg-cyan-50 px-2.5 py-1 font-semibold text-cyan-900">
                <Store className="h-3 w-3 text-cyan-600" />
                Avaliações Diretas (/avaliar):{" "}
                {rating.store_stars !== null && rating.store_stars !== undefined
                  ? `${rating.store_stars.toFixed(1).replace(".", ",")}★ (${rating.store_count ?? rating.total_mentions})`
                  : "Sem avaliações ainda"}
              </span>
            ) : (
              <>
                <span className="inline-flex items-center gap-1 rounded-lg bg-slate-100 px-2.5 py-1 font-semibold text-slate-700">
                  <Newspaper className="h-3 w-3 text-sky-600" />
                  Notícias:{" "}
                  {rating.news_stars !== null
                    ? `${rating.news_stars.toFixed(1).replace(".", ",")}★ (${rating.news_count})`
                    : "—"}
                </span>
                <span className="inline-flex items-center gap-1 rounded-lg bg-slate-100 px-2.5 py-1 font-semibold text-slate-700">
                  <Megaphone className="h-3 w-3 text-violet-600" />
                  Posts Redes:{" "}
                  {rating.posts_stars !== null && rating.posts_stars !== undefined
                    ? `${rating.posts_stars.toFixed(1).replace(".", ",")}★ (${rating.posts_count ?? 0})`
                    : "—"}
                </span>
                <span className="inline-flex items-center gap-1 rounded-lg bg-indigo-50 px-2.5 py-1 font-semibold text-indigo-900">
                  <MessageSquare className="h-3 w-3 text-indigo-600" />
                  Comentários Redes:{" "}
                  {rating.comments_stars !== null && rating.comments_stars !== undefined
                    ? `${rating.comments_stars.toFixed(1).replace(".", ",")}★ (${rating.comments_count ?? 0})`
                    : "—"}
                </span>
                {rating.neutral_count > 0 && rating.opinion_stars !== null && rating.opinion_stars !== undefined && (
                  <span
                    className="inline-flex items-center gap-1 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1 font-semibold text-amber-900"
                    title={`Excluindo ${rating.neutral_count} notícia(s)/tutorial(is) meramente informativos (neutros = 3★), a nota considerando apenas opiniões positivas e negativas é ${rating.opinion_stars.toFixed(1).replace(".", ",")}★`}
                  >
                    <Scale className="h-3 w-3 text-amber-600" />
                    Só opiniões (sem {rating.neutral_count} neutros):{" "}
                    {rating.opinion_stars.toFixed(1).replace(".", ",")}★
                  </span>
                )}
              </>
            )}
          </div>
        </div>
      </div>

      {/* Official Google Play / Apple App Store Rating vs Social/Press Gap Comparison (Shown on Store View!) */}
      {isOfficialAppStore &&
        rating.official_store_stars !== null &&
        rating.official_store_stars !== undefined &&
        rating.official_store_gap_reason && (
          <div className="mt-4 rounded-xl border border-emerald-200 bg-gradient-to-r from-emerald-50/70 via-white to-amber-50/60 p-3.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 font-bold uppercase tracking-wide text-emerald-900">
                <Scale className="h-3.5 w-3.5 text-emerald-700" />
                Lojas Oficiais vs. Redes Sociais &amp; Imprensa
              </span>
              {rating.official_store_gap !== null && rating.official_store_gap !== undefined && (
                <span
                  className={`rounded-full px-2.5 py-0.5 text-[11px] font-extrabold ${
                    Math.abs(rating.official_store_gap) >= 0.5
                      ? "border border-amber-300 bg-amber-100 text-amber-900"
                      : "bg-emerald-100 text-emerald-800"
                  }`}
                >
                  Diferença Redes vs. Lojas: Δ{" "}
                  {rating.official_store_gap > 0
                    ? `+${rating.official_store_gap.toFixed(1).replace(".", ",")}`
                    : rating.official_store_gap.toFixed(1).replace(".", ",")}
                  ★
                </span>
              )}
            </div>
            <p className="mt-2 leading-relaxed text-slate-800">
              <strong className="text-slate-900">Por que existe essa diferença?</strong>{" "}
              {rating.official_store_gap_reason}
            </p>
          </div>
        )}

      {/* WHY THIS RATING (AI Explanation) */}
      <div className="mt-4 rounded-xl border border-indigo-100 bg-indigo-50/50 p-3.5 text-xs leading-relaxed text-slate-800">
        <span className="mb-1 block text-[11px] font-bold uppercase tracking-wide text-indigo-800">
          Por que essa nota de {hasScore ? `${rating.stars.toFixed(1).replace(".", ",")}★` : "estrelas"}?
        </span>
        {rating.rating_reason}
      </div>

      {/* Positive vs Negative Drivers ("Por que temos notícias/comentários positivos e negativos?") */}
      {!compact && rating.total_mentions > 0 && (
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <div className="rounded-xl border border-emerald-200/80 bg-emerald-50/50 p-3 text-xs">
            <div className="mb-1.5 flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 font-bold text-emerald-900">
                <ThumbsUp className="h-3.5 w-3.5 text-emerald-600" />
                Por que temos Positivas ({rating.positive_count})
              </div>
              {onFilterSentiment && rating.positive_count > 0 && (
                <button
                  type="button"
                  onClick={() => onFilterSentiment(rating.system_id, "positivo")}
                  className="rounded-md bg-white px-2 py-0.5 text-[10px] font-bold text-emerald-700 shadow-sm hover:bg-emerald-100"
                >
                  Ver positivas →
                </button>
              )}
            </div>
            {rating.positive_summary && (
              <p className="mb-1.5 leading-relaxed text-emerald-950/90">{rating.positive_summary}</p>
            )}
            {rating.positive_drivers.length > 0 ? (
              <ul className="space-y-1 text-emerald-950">
                {rating.positive_drivers.map((d, i) => (
                  <li key={i} className="flex items-start gap-1.5">
                    <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500" />
                    <span>{d}</span>
                  </li>
                ))}
              </ul>
            ) : (
              !rating.positive_summary && (
                <p className="text-[11px] text-emerald-800/70">Sem registros positivos neste recorte.</p>
              )
            )}
          </div>

          <div className="rounded-xl border border-rose-200/80 bg-rose-50/50 p-3 text-xs">
            <div className="mb-1.5 flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 font-bold text-rose-900">
                <ThumbsDown className="h-3.5 w-3.5 text-rose-600" />
                Por que temos Negativas ({rating.negative_count})
              </div>
              {onFilterSentiment && rating.negative_count > 0 && (
                <button
                  type="button"
                  onClick={() => onFilterSentiment(rating.system_id, "negativo")}
                  className="rounded-md bg-white px-2 py-0.5 text-[10px] font-bold text-rose-700 shadow-sm hover:bg-rose-100"
                >
                  Ver negativas →
                </button>
              )}
            </div>
            {rating.negative_summary && (
              <p className="mb-1.5 leading-relaxed text-rose-950/90">{rating.negative_summary}</p>
            )}
            {rating.negative_drivers.length > 0 ? (
              <ul className="space-y-1 text-rose-950">
                {rating.negative_drivers.map((d, i) => (
                  <li key={i} className="flex items-start gap-1.5">
                    <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-rose-500" />
                    <span>{d}</span>
                  </li>
                ))}
              </ul>
            ) : (
              !rating.negative_summary && (
                <p className="text-[11px] text-rose-800/70">Nenhuma crítica negativa registrada neste recorte.</p>
              )
            )}
          </div>
        </div>
      )}
    </div>
  );
}
