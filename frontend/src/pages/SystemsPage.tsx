import { useState } from "react";
import {
  Activity,
  Award,
  Building2,
  Check,
  Copy,
  Cpu,
  Edit3,
  ExternalLink,
  Globe,
  Loader2,
  MapPin,
  Plus,
  Smartphone,
  Store,
  Tag,
  Trash2,
} from "lucide-react";
import type { MonitoredSystem, ProjectStarRating, SystemPayload } from "../types";
import { SystemFormModal } from "../components/SystemFormModal";
import { StarRow } from "../components/StarRatingCard";

interface Props {
  systems: MonitoredSystem[];
  starRatings?: ProjectStarRating[];
  storeStarRatings?: ProjectStarRating[];
  isAdmin?: boolean;
  onCreate: (payload: SystemPayload) => Promise<void>;
  onUpdate: (id: number, payload: SystemPayload) => Promise<void>;
  onDelete: (id: number) => Promise<void>;
  onScanSentiment: (systemId: number) => Promise<void>;
  onScanAwards: (systemId: number) => Promise<void>;
  onOpenProjectDashboard: (systemId: number) => void;
  onViewMentions: (systemId: number) => void;
  onViewTemporal: (systemId: number) => void;
  onViewAwards: (systemId: number) => void;
}

export function SystemsPage({
  systems,
  starRatings = [],
  storeStarRatings = [],
  isAdmin = false,
  onCreate,
  onUpdate,
  onDelete,
  onScanSentiment,
  onScanAwards,
  onOpenProjectDashboard,
  onViewMentions,
  onViewTemporal,
  onViewAwards,
}: Props) {
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<MonitoredSystem | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [copiedPublicSlug, setCopiedPublicSlug] = useState<string | null>(null);

  const handleCopyPublicLink = async (slug: string) => {
    const url = `${window.location.origin}/avaliar/${encodeURIComponent(slug)}`;
    try {
      await navigator.clipboard.writeText(url);
      setCopiedPublicSlug(slug);
      setTimeout(() => setCopiedPublicSlug(null), 2000);
    } catch {
      // ignore
    }
  };

  const handleOpenNew = () => {
    setEditing(null);
    setModalOpen(true);
  };

  const handleEdit = (sys: MonitoredSystem) => {
    setEditing(sys);
    setModalOpen(true);
  };

  const handleAction = async (key: string, fn: () => Promise<void>) => {
    setBusyKey(key);
    try {
      await fn();
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-2xl font-bold tracking-tight text-slate-900">
            Sistemas & Iniciativas Monitoradas
          </h2>
          <p className="text-sm text-slate-500">
            Cadastre URLs, palavras-chave e descreva cada sistema para monitorar sentimento e localizar premiações mundiais.
          </p>
        </div>

        {isAdmin ? (
          <button
            onClick={handleOpenNew}
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-indigo-700"
          >
            <Plus className="h-4 w-4" />
            Novo Sistema
          </button>
        ) : (
          <span className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2 text-xs font-semibold text-amber-900">
            Modo somente leitura — entre como Admin (saulomartins.costa@gmail.com) para incluir, editar ou excluir
          </span>
        )}
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        {systems.map((sys) => {
          const sentBusy = busyKey === `sent-${sys.id}`;
          const awardBusy = busyKey === `award-${sys.id}`;
          const sysRating = starRatings.find((r) => r.system_id === sys.id);
          const storeRating = storeStarRatings.find((r) => r.system_id === sys.id);
          return (
            <div
              key={sys.id}
              className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"
            >
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-lg font-bold text-slate-900">{sys.name}</h3>
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                          sys.access_scope === "interno"
                            ? "border border-violet-200 bg-violet-50 text-violet-800"
                            : "border border-sky-200 bg-sky-50 text-sky-800"
                        }`}
                        title={
                          sys.access_scope === "interno"
                            ? "Uso Interno do Órgão — acesso na loja /avaliar exclusivo via SEG.ID"
                            : "Uso Externo ao Órgão — acesso na loja /avaliar via Google (Gmail), Apple ou conta cadastrada"
                        }
                      >
                        {sys.access_scope === "interno" ? (
                          <>
                            <Building2 className="h-3 w-3" /> Uso Interno (SEG.ID)
                          </>
                        ) : (
                          <>
                            <Globe className="h-3 w-3" /> Uso Externo (Cidadão)
                          </>
                        )}
                      </span>
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                          sys.stage === "producao"
                            ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                            : "bg-amber-50 text-amber-700 border border-amber-200"
                        }`}
                      >
                        {sys.stage === "producao" ? "Em Produção" : "Iniciativa / Em Dev"}
                      </span>
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                          sys.uses_ai === "sem_ia"
                            ? "bg-slate-100 text-slate-700"
                            : "bg-indigo-50 text-indigo-700 border border-indigo-200"
                        }`}
                      >
                        <Cpu className="h-3 w-3" />
                        {sys.uses_ai === "com_ia"
                          ? "Com IA"
                          : sys.uses_ai === "hibrido"
                          ? "Híbrido (IA)"
                          : "Sem IA"}
                      </span>
                    </div>
                    <p className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                      <span>
                        {sys.citizen_area} • {sys.organization_type}
                      </span>
                      {(sys.municipality || sys.state_uf) ? (
                        <span className="inline-flex items-center gap-1 rounded-md bg-emerald-50 px-2 py-0.5 font-semibold text-emerald-700">
                          <MapPin className="h-3 w-3" />
                          {[sys.municipality, sys.state_uf].filter(Boolean).join(" / ")}
                        </span>
                      ) : (
                        <span>• {sys.country}</span>
                      )}
                    </p>
                  </div>

                  {isAdmin && (
                    <div className="flex shrink-0 items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => handleEdit(sys)}
                        className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
                        title="Editar sistema"
                      >
                        <Edit3 className="h-3.5 w-3.5" /> Editar
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          if (confirm(`Remover "${sys.name}" e todos os dados coletados?`)) {
                            onDelete(sys.id);
                          }
                        }}
                        className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-white px-2 py-1.5 text-xs font-semibold text-rose-600 hover:bg-rose-50"
                        title="Excluir sistema"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  )}
                </div>

                <p className="text-sm leading-relaxed text-slate-700">{sys.description}</p>

                {(sysRating || storeRating) && (
                  <div className="grid gap-2.5 sm:grid-cols-2">
                    <div className="rounded-xl border border-indigo-200/80 bg-indigo-50/40 p-3 text-xs">
                      <div className="flex items-center justify-between gap-1 text-[10px] font-bold uppercase text-indigo-800">
                        <span className="inline-flex items-center gap-1">
                          <Globe className="h-3 w-3" /> Redes Sociais &amp; Mídia
                        </span>
                        <span className="text-slate-500">{sysRating?.total_mentions ?? 0} menções</span>
                      </div>
                      <div className="mt-1.5 flex items-center gap-2">
                        <span className="text-lg font-extrabold text-slate-900">
                          {sysRating && sysRating.total_mentions > 0
                            ? sysRating.stars.toFixed(1).replace(".", ",")
                            : "—"}
                        </span>
                        {sysRating && sysRating.total_mentions > 0 && (
                          <StarRow stars={sysRating.stars} size="sm" />
                        )}
                      </div>
                      {sysRating && (
                        <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-slate-600">
                          {sysRating.rating_reason}
                        </p>
                      )}
                    </div>

                    <div className="rounded-xl border border-cyan-200/80 bg-cyan-50/40 p-3 text-xs">
                      <div className="flex items-center justify-between gap-1 text-[10px] font-bold uppercase text-cyan-900">
                        <span className="inline-flex items-center gap-1">
                          <Store className="h-3 w-3" /> Loja Pública (/avaliar)
                        </span>
                        <span className="text-slate-500">
                          {storeRating?.total_mentions ?? sys.store_reviews_count ?? 0} aval.
                        </span>
                      </div>
                      <div className="mt-1.5 flex items-center gap-2">
                        <span className="text-lg font-extrabold text-slate-900">
                          {storeRating && storeRating.total_mentions > 0
                            ? storeRating.stars.toFixed(1).replace(".", ",")
                            : "—"}
                        </span>
                        {storeRating && storeRating.total_mentions > 0 && (
                          <StarRow stars={storeRating.stars} size="sm" />
                        )}
                      </div>
                      <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-slate-600">
                        {storeRating && storeRating.total_mentions > 0
                          ? storeRating.rating_reason
                          : "Sem avaliações diretas na loja /avaliar ainda."}
                      </p>
                    </div>
                  </div>
                )}

                {sys.ai_details && (
                  <p className="rounded-lg bg-indigo-50/60 px-3 py-2 text-xs text-indigo-900">
                    <strong>Uso de IA:</strong> {sys.ai_details}
                  </p>
                )}

                {/* App Store monitoring status */}
                <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                  <span className="inline-flex items-center gap-1 font-semibold text-slate-500">
                    <Smartphone className="h-3.5 w-3.5" /> Lojas de Apps:
                  </span>
                  {sys.google_play_url ? (
                    <a
                      href={sys.google_play_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 font-semibold text-emerald-800 border border-emerald-200 hover:bg-emerald-100"
                    >
                      Google Play ativa <ExternalLink className="h-2.5 w-2.5" />
                    </a>
                  ) : null}
                  {sys.apple_store_url ? (
                    <a
                      href={sys.apple_store_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 rounded-full bg-slate-900 px-2.5 py-0.5 font-semibold text-white hover:bg-slate-800"
                    >
                      Apple App Store ativa <ExternalLink className="h-2.5 w-2.5" />
                    </a>
                  ) : null}
                  {!sys.google_play_url && !sys.apple_store_url && (
                    <span className="rounded-full bg-slate-100 px-2.5 py-0.5 font-medium text-slate-500">
                      Somente Web (não monitora Google Play / App Store)
                    </span>
                  )}
                </div>

                {/* URLs */}
                {sys.urls.length > 0 && (
                  <div className="space-y-1">
                    <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                      <Globe className="h-3.5 w-3.5" /> URLs monitoradas
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {sys.urls.map((u) => (
                        <a
                          key={u}
                          href={u}
                          target="_blank"
                          rel="noreferrer"
                          className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-indigo-700 hover:underline"
                        >
                          {u}
                        </a>
                      ))}
                    </div>
                  </div>
                )}

                {/* Keywords */}
                {sys.keywords.length > 0 && (
                  <div className="space-y-1">
                    <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                      <Tag className="h-3.5 w-3.5" /> Palavras-chave & Hashtags
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {sys.keywords.map((kw) => (
                        <span
                          key={kw}
                          className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs text-slate-700"
                        >
                          {kw}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              <div className="mt-5 border-t border-slate-100 pt-4">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
                  <div className="flex flex-wrap items-center gap-3">
                    <button
                      type="button"
                      onClick={() => onOpenProjectDashboard(sys.id)}
                      className="inline-flex items-center gap-1 rounded-md bg-indigo-50 px-2 py-0.5 font-bold text-indigo-700 hover:bg-indigo-100"
                    >
                      Visão do projeto →
                    </button>
                    <button
                      type="button"
                      onClick={() => onViewMentions(sys.id)}
                      className="inline-flex items-center gap-1 font-medium text-slate-700 hover:text-indigo-700 hover:underline"
                    >
                      <strong className="text-slate-900">{sys.mentions_count}</strong> menções →
                    </button>
                    <button
                      type="button"
                      onClick={() => onViewTemporal(sys.id)}
                      className="inline-flex items-center gap-1 font-semibold text-cyan-700 hover:underline"
                    >
                      Temporal (7d–1a) →
                    </button>
                  </div>
                  <button
                    type="button"
                    onClick={() => onViewAwards(sys.id)}
                    className="inline-flex items-center gap-1 font-semibold text-indigo-700 hover:underline"
                  >
                    <strong>{sys.awards_count}</strong> premiações →
                  </button>
                </div>

                {/* Public Citizen Store Link */}
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-cyan-200/80 bg-cyan-50/50 px-3 py-2 text-xs">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-cyan-900">
                    <Store className="h-3.5 w-3.5 text-cyan-700" />
                    Link público p/ cidadãos avaliarem:
                  </span>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => handleCopyPublicLink(sys.slug)}
                      className="inline-flex items-center gap-1 rounded-lg border border-cyan-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-cyan-800 hover:bg-cyan-100"
                    >
                      {copiedPublicSlug === sys.slug ? (
                        <>
                          <Check className="h-3 w-3 text-emerald-600" /> Copiado!
                        </>
                      ) : (
                        <>
                          <Copy className="h-3 w-3" /> Copiar link
                        </>
                      )}
                    </button>
                    <a
                      href={`/avaliar/${encodeURIComponent(sys.slug)}`}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 rounded-lg bg-cyan-700 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-cyan-800"
                    >
                      Abrir loja <ExternalLink className="h-3 w-3" />
                    </a>
                  </div>
                </div>

                {isAdmin && (
                  <div className="grid grid-cols-2 gap-2.5">
                    <button
                      onClick={() => handleAction(`sent-${sys.id}`, () => onScanSentiment(sys.id))}
                      disabled={sentBusy}
                      className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                    >
                      {sentBusy ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin text-indigo-600" />
                      ) : (
                        <Activity className="h-3.5 w-3.5 text-indigo-600" />
                      )}
                      Monitorar Sentimento
                    </button>

                    <button
                      onClick={() => handleAction(`award-${sys.id}`, () => onScanAwards(sys.id))}
                      disabled={awardBusy}
                      className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-indigo-600 px-3 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
                    >
                      {awardBusy ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Award className="h-3.5 w-3.5" />
                      )}
                      Buscar Prêmios Mundiais
                    </button>
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {modalOpen && (
        <SystemFormModal
          key={editing ? String(editing.id) : "new"}
          initial={editing}
          onClose={() => setModalOpen(false)}
          onSave={async (payload) => {
            if (editing) {
              await onUpdate(editing.id, payload);
            } else {
              await onCreate(payload);
            }
          }}
        />
      )}
    </div>
  );
}
