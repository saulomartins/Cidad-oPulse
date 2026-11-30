import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  Clock,
  Edit3,
  ExternalLink,
  Loader2,
  MessageSquare,
  Reply,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
  Star,
  Store,
  Trash2,
} from "lucide-react";
import { api } from "../api/client";
import type {
  ManagementCitizenReview,
  ManagementCitizenReviewsResponse,
  MonitoredSystem,
} from "../types";
import { SentimentBadge } from "../components/SentimentBadge";
import { StarRow } from "../components/StarRatingCard";

interface Props {
  systems: MonitoredSystem[];
  initialSystemId?: number | null;
  isAdmin?: boolean;
  onToast: (msg: string) => void;
}

const CATEGORY_LABELS: Record<string, { label: string; cls: string }> = {
  elogio: { label: "Elogio", cls: "bg-emerald-50 text-emerald-800 border-emerald-200" },
  sugestao: { label: "Sugestão", cls: "bg-indigo-50 text-indigo-800 border-indigo-200" },
  bug: { label: "Erro / Bug", cls: "bg-rose-50 text-rose-800 border-rose-200" },
  acesso: { label: "Acesso / Login", cls: "bg-amber-50 text-amber-800 border-amber-200" },
  geral: { label: "Opinião Geral", cls: "bg-slate-100 text-slate-700 border-slate-200" },
};

export function CitizenReviewsPage({
  systems,
  initialSystemId,
  isAdmin = false,
  onToast,
}: Props) {
  const [selectedSystemId, setSelectedSystemId] = useState<string>(
    initialSystemId ? String(initialSystemId) : ""
  );
  const [accessScopeFilter, setAccessScopeFilter] = useState<"all" | "externo" | "interno">("all");
  const [repliedFilter, setRepliedFilter] = useState<"all" | "pending" | "replied">("all");
  const [starsFilter, setStarsFilter] = useState<string>("");
  const [search, setSearch] = useState("");
  const [data, setData] = useState<ManagementCitizenReviewsResponse | null>(null);
  const [loading, setLoading] = useState(false);

  // Per-review inline reply composer state
  const [openReplyId, setOpenReplyId] = useState<number | null>(null);
  const [replyText, setReplyText] = useState("");
  const [replyAuthor, setReplyAuthor] = useState("Equipe Oficial");
  const [savingReply, setSavingReply] = useState(false);
  const [suggestingId, setSuggestingId] = useState<number | null>(null);

  useEffect(() => {
    setSelectedSystemId(initialSystemId ? String(initialSystemId) : "");
  }, [initialSystemId]);

  const loadReviews = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.listCitizenReviews({
        systemId: selectedSystemId ? Number(selectedSystemId) : null,
        accessScope: accessScopeFilter,
        replied: repliedFilter,
        stars: starsFilter ? Number(starsFilter) : null,
      });
      setData(res);
    } finally {
      setLoading(false);
    }
  }, [selectedSystemId, accessScopeFilter, repliedFilter, starsFilter]);

  useEffect(() => {
    loadReviews();
  }, [loadReviews]);

  const openEditor = (rev: ManagementCitizenReview) => {
    setOpenReplyId(rev.id);
    setReplyText(rev.admin_reply || "");
    setReplyAuthor(rev.admin_reply_author || "Equipe Oficial");
  };

  const handleSuggestAI = async (rev: ManagementCitizenReview) => {
    setSuggestingId(rev.id);
    setOpenReplyId(rev.id);
    if (!replyAuthor.trim()) setReplyAuthor("Equipe Oficial");
    try {
      const res = await api.suggestCitizenReviewReply(rev.id);
      setReplyText(res.suggested_reply);
    } finally {
      setSuggestingId(null);
    }
  };

  const handleSaveReply = async (reviewId: number) => {
    if (replyText.trim().length < 2) return;
    setSavingReply(true);
    try {
      await api.replyCitizenReview(reviewId, {
        reply: replyText.trim(),
        author: replyAuthor.trim() || "Equipe Oficial",
      });
      setOpenReplyId(null);
      setReplyText("");
      await loadReviews();
      onToast("Resposta oficial publicada! Ela já está visível publicamente na loja /avaliar.");
    } finally {
      setSavingReply(false);
    }
  };

  const handleDeleteReply = async (reviewId: number) => {
    if (!window.confirm("Remover a resposta oficial desta avaliação?")) return;
    await api.deleteCitizenReviewReply(reviewId);
    await loadReviews();
    onToast("Resposta oficial removida.");
  };

  const visibleReviews = (data?.reviews || []).filter((r) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return (
      r.comment.toLowerCase().includes(q) ||
      r.author_name.toLowerCase().includes(q) ||
      r.system_name.toLowerCase().includes(q) ||
      r.admin_reply.toLowerCase().includes(q)
    );
  });

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <Store className="h-6 w-6 text-indigo-600" />
            Avaliações da Loja Pública &amp; Respostas Oficiais
          </h2>
          <p className="text-sm text-slate-500">
            Leia as avaliações enviadas pelos cidadãos em <code>/avaliar</code> e publique respostas oficiais da equipe diretamente visíveis na loja.
          </p>
        </div>

        <a
          href="/avaliar"
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1.5 rounded-xl border border-cyan-300 bg-cyan-50 px-4 py-2 text-xs font-semibold text-cyan-900 shadow-sm hover:bg-cyan-100"
        >
          <Store className="h-4 w-4 text-cyan-700" />
          Abrir Loja Pública (/avaliar)
          <ExternalLink className="h-3.5 w-3.5" />
        </a>
      </div>

      {/* KPI Strip */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
            Total na Loja
            <MessageSquare className="h-4 w-4 text-indigo-500" />
          </div>
          <div className="mt-1.5 text-3xl font-bold text-slate-900">{data?.total ?? 0}</div>
          <p className="mt-1 text-xs text-slate-500">Avaliações diretas de cidadãos</p>
        </div>

        <div className="rounded-2xl border border-amber-200 bg-amber-50/40 p-4 shadow-sm">
          <div className="flex items-center justify-between text-xs font-semibold uppercase text-amber-800">
            Aguardando Resposta
            <Clock className="h-4 w-4 text-amber-600" />
          </div>
          <div className="mt-1.5 text-3xl font-bold text-amber-900">{data?.pending_reply ?? 0}</div>
          <p className="mt-1 text-xs text-amber-800/80">Comentários ainda sem resposta oficial</p>
        </div>

        <div className="rounded-2xl border border-emerald-200 bg-emerald-50/40 p-4 shadow-sm">
          <div className="flex items-center justify-between text-xs font-semibold uppercase text-emerald-800">
            Respondidas
            <CheckCircle2 className="h-4 w-4 text-emerald-600" />
          </div>
          <div className="mt-1.5 text-3xl font-bold text-emerald-900">{data?.replied ?? 0}</div>
          <p className="mt-1 text-xs text-emerald-800/80">Com resposta visível na loja</p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
            Nota Média na Loja
            <Star className="h-4 w-4 fill-amber-400 text-amber-400" />
          </div>
          <div className="mt-1.5 flex items-center gap-2">
            <span className="text-3xl font-bold text-slate-900">
              {data && data.total > 0 ? data.avg_stars.toFixed(1).replace(".", ",") : "—"}
            </span>
            {data && data.total > 0 && <StarRow stars={data.avg_stars} size="sm" />}
          </div>
          <p className="mt-1 text-xs text-slate-500">Média das avaliações diretas</p>
        </div>
      </div>

      {/* Filters */}
      <div className="grid gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm md:grid-cols-12">
        <div className="relative md:col-span-3">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Buscar comentário, autor ou resposta..."
            className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-indigo-500 focus:outline-none"
          />
        </div>

        <select
          value={selectedSystemId}
          onChange={(e) => setSelectedSystemId(e.target.value)}
          className="rounded-xl border border-slate-300 px-3 py-2 text-sm md:col-span-2"
        >
          <option value="">Todos os projetos</option>
          {systems.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>

        <select
          value={accessScopeFilter}
          onChange={(e) => setAccessScopeFilter(e.target.value as "all" | "externo" | "interno")}
          className="rounded-xl border border-slate-300 px-3 py-2 text-sm md:col-span-2"
        >
          <option value="all">Externos + Internos</option>
          <option value="externo">Uso Externo (Gmail/Apple)</option>
          <option value="interno">Uso Interno (SEG.ID)</option>
        </select>

        <select
          value={starsFilter}
          onChange={(e) => setStarsFilter(e.target.value)}
          className="rounded-xl border border-slate-300 px-3 py-2 text-sm md:col-span-2"
        >
          <option value="">Todas estrelas</option>
          {[5, 4, 3, 2, 1].map((n) => (
            <option key={n} value={n}>
              {n} estrela{n > 1 ? "s" : ""}
            </option>
          ))}
        </select>

        <div className="flex items-center gap-1 rounded-xl bg-slate-100 p-1 text-xs font-semibold md:col-span-3">
          {(
            [
              { id: "all", label: "Todas" },
              { id: "pending", label: "Pendentes" },
              { id: "replied", label: "Respondidas" },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setRepliedFilter(tab.id)}
              className={`flex-1 rounded-lg py-1.5 transition ${
                repliedFilter === tab.id ? "bg-white text-indigo-700 shadow-sm" : "text-slate-600"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Reviews List */}
      {loading && !data ? (
        <div className="flex items-center justify-center rounded-2xl border border-slate-200 bg-white py-16 text-sm text-slate-500">
          <Loader2 className="mr-2 h-5 w-5 animate-spin text-indigo-600" /> Carregando avaliações da loja...
        </div>
      ) : visibleReviews.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white py-14 text-center">
          <p className="text-sm font-semibold text-slate-700">
            Nenhuma avaliação encontrada com os filtros selecionados.
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Compartilhe o link <code>/avaliar</code> com usuários para começar a receber avaliações e responder por aqui.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {visibleReviews.map((rev) => {
            const cat = CATEGORY_LABELS[rev.category] || CATEGORY_LABELS.geral;
            const isEditingThis = openReplyId === rev.id;
            return (
              <div
                key={rev.id}
                className={`rounded-2xl border bg-white p-5 shadow-sm transition ${
                  rev.admin_reply ? "border-slate-200" : "border-amber-200 ring-1 ring-amber-100/70"
                }`}
              >
                {/* Top row */}
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="rounded-md bg-indigo-50 px-2 py-0.5 font-bold text-indigo-700">
                        {rev.system_name}
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                          rev.system_access_scope === "interno"
                            ? "bg-violet-100 text-violet-800"
                            : "bg-sky-100 text-sky-800"
                        }`}
                      >
                        {rev.system_access_scope === "interno" ? "Interno • SEG.ID" : "Externo • Cidadão"}
                      </span>
                      <span className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${cat.cls}`}>
                        {cat.label}
                      </span>
                      {rev.admin_reply ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-emerald-800">
                          <CheckCircle2 className="h-3 w-3" /> Respondida
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-900">
                          <Clock className="h-3 w-3" /> Aguardando resposta
                        </span>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-2 pt-0.5">
                      <span className="text-sm font-bold text-slate-900">{rev.author_name}</span>
                      {rev.author_email && (
                        <span className="font-mono text-[11px] text-slate-500">({rev.author_email})</span>
                      )}
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                          rev.author_provider === "segid"
                            ? "bg-violet-100 text-violet-800"
                            : "bg-slate-100 text-slate-500"
                        }`}
                      >
                        {rev.author_provider === "segid"
                          ? "SEG.ID (Corporativo)"
                          : rev.author_provider === "google"
                          ? "Google"
                          : rev.author_provider === "apple"
                          ? "Apple"
                          : "Conta cadastrada"}
                      </span>
                      <StarRow stars={rev.stars} size="sm" />
                      <span className="text-[11px] text-slate-400">
                        {rev.updated_at ? new Date(rev.updated_at).toLocaleString("pt-BR") : ""}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    <SentimentBadge sentiment={rev.sentiment} />
                    {rev.system_slug && (
                      <a
                        href={`/avaliar/${encodeURIComponent(rev.system_slug)}`}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-100"
                      >
                        Ver na loja <ExternalLink className="h-3 w-3" />
                      </a>
                    )}
                  </div>
                </div>

                {/* Citizen Comment */}
                <p className="mt-3 whitespace-pre-line rounded-xl bg-slate-50 p-3.5 text-sm leading-relaxed text-slate-800">
                  “{rev.comment}”
                </p>

                {rev.sentiment_reason && (
                  <p className="mt-2 text-xs text-slate-500">
                    <strong className="text-slate-700">Análise da IA:</strong> {rev.sentiment_reason}
                  </p>
                )}

                {/* Existing Official Reply */}
                {rev.admin_reply && !isEditingThis && (
                  <div className="mt-3.5 rounded-xl border border-indigo-200 bg-indigo-50/60 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 text-xs font-bold text-indigo-900">
                        <ShieldCheck className="h-4 w-4 text-indigo-600" />
                        Resposta Oficial • {rev.admin_reply_author || "Equipe Oficial"}
                        {rev.admin_replied_at && (
                          <span className="font-normal text-indigo-700">
                            ({new Date(rev.admin_replied_at).toLocaleString("pt-BR")})
                          </span>
                        )}
                      </span>

                      {isAdmin && (
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => openEditor(rev)}
                            className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-100"
                          >
                            <Edit3 className="h-3 w-3" /> Editar
                          </button>
                          <button
                            type="button"
                            onClick={() => handleDeleteReply(rev.id)}
                            className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-50"
                          >
                            <Trash2 className="h-3 w-3" /> Remover
                          </button>
                        </div>
                      )}
                    </div>
                    <p className="mt-2 whitespace-pre-line text-xs leading-relaxed text-slate-800">
                      {rev.admin_reply}
                    </p>
                  </div>
                )}

                {/* Admin Reply Action Button (when not yet replied and not editing) */}
                {isAdmin && !rev.admin_reply && !isEditingThis && (
                  <div className="mt-3.5 flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => openEditor(rev)}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white shadow-sm hover:bg-indigo-700"
                    >
                      <Reply className="h-3.5 w-3.5" /> Responder cidadão
                    </button>
                    <button
                      type="button"
                      onClick={() => handleSuggestAI(rev)}
                      disabled={suggestingId === rev.id}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-indigo-200 bg-indigo-50 px-3.5 py-2 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 disabled:opacity-50"
                    >
                      {suggestingId === rev.id ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Sparkles className="h-3.5 w-3.5" />
                      )}
                      Sugerir resposta com IA
                    </button>
                  </div>
                )}

                {/* Admin Inline Reply Composer */}
                {isAdmin && isEditingThis && (
                  <div className="mt-4 space-y-3 rounded-xl border border-indigo-300 bg-indigo-50/40 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-bold text-indigo-900">
                        Escrever Resposta Oficial (ficará visível publicamente em /avaliar)
                      </span>
                      <button
                        type="button"
                        onClick={() => handleSuggestAI(rev)}
                        disabled={suggestingId === rev.id}
                        className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-100 disabled:opacity-50"
                      >
                        {suggestingId === rev.id ? (
                          <Loader2 className="h-3 w-3 animate-spin" />
                        ) : (
                          <Sparkles className="h-3 w-3" />
                        )}
                        Sugerir com IA
                      </button>
                    </div>

                    <div className="grid gap-2 sm:grid-cols-3">
                      <div className="sm:col-span-1">
                        <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                          Assinatura da Equipe
                        </label>
                        <input
                          value={replyAuthor}
                          onChange={(e) => setReplyAuthor(e.target.value)}
                          placeholder="Ex.: Equipe SEE-MG / Prodemge"
                          className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
                        />
                      </div>
                    </div>

                    <textarea
                      rows={3}
                      value={replyText}
                      onChange={(e) => setReplyText(e.target.value)}
                      placeholder="Escreva a resposta oficial para o cidadão..."
                      className="w-full rounded-xl border border-slate-300 bg-white p-3 text-xs leading-relaxed focus:border-indigo-500 focus:outline-none"
                    />

                    <div className="flex items-center justify-end gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          setOpenReplyId(null);
                          setReplyText("");
                        }}
                        className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                      >
                        Cancelar
                      </button>
                      <button
                        type="button"
                        onClick={() => handleSaveReply(rev.id)}
                        disabled={savingReply || replyText.trim().length < 2}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-indigo-700 disabled:opacity-50"
                      >
                        {savingReply ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        ) : (
                          <Send className="h-3.5 w-3.5" />
                        )}
                        Publicar Resposta Oficial
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
