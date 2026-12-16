from __future__ import annotations

import html
import json
import re
import unicodedata
from typing import Any
from urllib.parse import urlparse


STOPWORDS_PT_EN = {
    "a", "o", "as", "os", "um", "uma", "uns", "umas", "de", "do", "da", "dos", "das",
    "em", "no", "na", "nos", "nas", "por", "para", "com", "sem", "sob", "sobre",
    "entre", "ate", "apos", "ante", "contra", "desde", "que", "qual", "quais", "quem",
    "como", "onde", "quando", "porque", "porquê", "mais", "menos", "muito", "muita",
    "muitos", "muitas", "pouco", "todo", "toda", "todos", "todas", "outro", "outra",
    "este", "esta", "esse", "essa", "isso", "isto", "aquele", "aquela", "ele", "ela",
    "eles", "elas", "meu", "minha", "meus", "minhas", "nosso", "nossa", "seu", "sua", "seus", "suas", "foi", "ser",
    "sao", "são", "esta", "está", "estao", "estão", "tem", "têm", "ter", "pode",
    "permite", "permitem", "sistema", "sistemas", "plataforma", "portal", "aplicativo",
    "app", "site", "web", "online", "digital", "publico", "público", "publica", "pública",
    "cidadao", "cidadão", "cidadaos", "cidadãos", "atendimento", "servico", "serviço",
    "servicos", "serviços", "governo", "estadual", "municipal", "federal", "nacional",
    "brasil", "novo", "nova", "novos", "novas", "melhor", "maior", "tambem", "também",
    "atraves", "através", "sobre", "apoio", "gestao", "gestão", "dados", "informacoes",
    "informações", "projeto", "iniciativa", "solucao", "solução", "software", "ferramenta",
    "the", "and", "for", "with", "from", "that", "this", "are", "was", "were", "has",
    "have", "not", "but", "can", "all", "one", "out", "use", "using", "http", "https",
    "www", "gov", "org", "com", "net", "br",
}

GENERIC_HOST_PARTS = {
    "gov", "com", "org", "net", "edu", "br", "www", "site", "app", "portal",
    "noticias", "news", "agencia", "prefeitura", "governo", "estado", "mg", "sp", "rj",
}

BRAZIL_STATES: dict[str, dict[str, Any]] = {
    "AC": {"name": "Acre", "demonyms": ["acreano", "acreana"]},
    "AL": {"name": "Alagoas", "demonyms": ["alagoano", "alagoana"]},
    "AP": {"name": "Amapá", "demonyms": ["amapaense"]},
    "AM": {"name": "Amazonas", "demonyms": ["amazonense"]},
    "BA": {"name": "Bahia", "demonyms": ["baiano", "baiana"]},
    "CE": {"name": "Ceará", "demonyms": ["cearense"]},
    "DF": {"name": "Distrito Federal", "demonyms": ["brasiliense"]},
    "ES": {"name": "Espírito Santo", "demonyms": ["capixaba"]},
    "GO": {"name": "Goiás", "demonyms": ["goiano", "goiana"]},
    "MA": {"name": "Maranhão", "demonyms": ["maranhense"]},
    "MT": {"name": "Mato Grosso", "demonyms": ["mato-grossense"]},
    "MS": {"name": "Mato Grosso do Sul", "demonyms": ["sul-mato-grossense"]},
    "MG": {"name": "Minas Gerais", "demonyms": ["mineiro", "mineira"]},
    "PA": {"name": "Pará", "demonyms": ["paraense"]},
    "PB": {"name": "Paraíba", "demonyms": ["paraibano", "paraibana"]},
    "PR": {"name": "Paraná", "demonyms": ["paranaense"]},
    "PE": {"name": "Pernambuco", "demonyms": ["pernambucano", "pernambucana"]},
    "PI": {"name": "Piauí", "demonyms": ["piauiense"]},
    "RJ": {"name": "Rio de Janeiro", "demonyms": ["fluminense", "carioca"]},
    "RN": {"name": "Rio Grande do Norte", "demonyms": ["potiguar", "norte-rio-grandense"]},
    "RS": {"name": "Rio Grande do Sul", "demonyms": ["gaucho", "gaucha", "sul-rio-grandense"]},
    "RO": {"name": "Rondônia", "demonyms": ["rondoniense"]},
    "RR": {"name": "Roraima", "demonyms": ["roraimense"]},
    "SC": {"name": "Santa Catarina", "demonyms": ["catarinense"]},
    "SP": {"name": "São Paulo", "demonyms": ["paulista", "paulistano"]},
    "SE": {"name": "Sergipe", "demonyms": ["sergipano", "sergipana"]},
    "TO": {"name": "Tocantins", "demonyms": ["tocantinense"]},
}

# Major cities & regions per Brazilian state (unambiguous names; excludes common nouns like "serra", "vitoria", "natal", "palmas", "campos")
MAJOR_CITIES_BY_STATE: dict[str, list[str]] = {
    "MG": [
        "belo horizonte", "uberlandia", "contagem", "juiz de fora", "betim", "montes claros",
        "ribeirao das neves", "uberaba", "governador valadares", "ipatinga", "sete lagoas",
        "divinopolis", "santa luzia", "ibirite", "pocos de caldas", "patos de minas",
        "pouso alegre", "teofilo otoni", "barbacena", "sabara", "varginha", "conselheiro lafaiete",
        "vespasiano", "itabira", "araguari", "passos", "uba", "coronel fabriciano", "muriae",
        "ituiutaba", "araxa", "lavras", "itajuba", "itauna", "paracatu", "para de minas",
        "nova lima", "caratinga", "campo belo", "alfenas", "timoteo", "manhuacu", "unai",
        "curvelo", "joao monlevade", "tres coracoes", "vicosa", "cataguases", "ouro preto",
        "mariana", "diamantina", "sao joao del rei", "formiga", "patrocinio", "janauba",
        "triangulo mineiro", "sul de minas", "zona da mata", "norte de minas", "vale do aco",
        "jequitinhonha", "alto paranaiba", "campo das vertentes",
    ],
    "SP": ["campinas", "guarulhos", "sao bernardo", "santo andre", "osasco", "sorocaba", "ribeirao preto", "sao jose dos campos", "bauru", "piracicaba", "jundiai"],
    "RJ": ["niteroi", "duque de caxias", "nova iguacu", "petropolis", "volta redonda", "macae", "cabo frio"],
    "PR": ["curitiba", "londrina", "maringa", "ponta grossa", "cascavel", "foz do iguacu"],
    "RS": ["porto alegre", "caxias do sul", "pelotas", "canoas", "santa maria", "gravatai", "novo hamburgo"],
    "SC": ["florianopolis", "joinville", "blumenau", "chapeco", "itajai", "balneario camboriu"],
    "BA": ["salvador", "feira de santana", "vitoria da conquista", "camacari", "ilheus", "itabuna"],
    "PE": ["recife", "olinda", "jaboatao", "caruaru", "petrolina"],
    "CE": ["fortaleza", "caucaia", "juazeiro do norte", "sobral"],
    "GO": ["goiania", "aparecida de goiania", "anapolis", "rio verde"],
    "DF": ["brasilia", "taguatinga", "ceilandia"],
    "ES": ["vila velha", "cariacica", "cachoeiro de itapemirim"],
    "PA": ["belem", "ananindeua", "santarem", "maraba"],
    "AM": ["manaus", "parintins"],
    "MA": ["sao luis", "imperatriz"],
    "RN": ["mossoro"],
    "PB": ["joao pessoa", "campina grande"],
    "AL": ["maceio", "arapiraca"],
    "SE": ["aracaju"],
    "PI": ["teresina", "parnaiba"],
    "MT": ["cuiaba", "varzea grande", "rondonopolis", "sinop"],
    "MS": ["campo grande", "dourados"],
    "TO": ["araguaina"],
    "RO": ["porto velho", "ji-parana"],
    "AC": ["rio branco"],
    "AP": ["macapa"],
    "RR": ["boa vista"],
}

# Official ANATEL Brazilian DDD area codes mapped to state UF
BRAZIL_DDD_TO_STATE: dict[str, str] = {
    # SP
    "11": "SP", "12": "SP", "13": "SP", "14": "SP", "15": "SP", "16": "SP", "17": "SP", "18": "SP", "19": "SP",
    # RJ / ES
    "21": "RJ", "22": "RJ", "24": "RJ", "27": "ES", "28": "ES",
    # MG (Minas Gerais ONLY: 31, 32, 33, 34, 35, 37, 38)
    "31": "MG", "32": "MG", "33": "MG", "34": "MG", "35": "MG", "37": "MG", "38": "MG",
    # PR / SC / RS
    "41": "PR", "42": "PR", "43": "PR", "44": "PR", "45": "PR", "46": "PR",
    "47": "SC", "48": "SC", "49": "SC",
    "51": "RS", "53": "RS", "54": "RS", "55": "RS",
    # Centro-Oeste / Norte
    "61": "DF", "62": "GO", "63": "TO", "64": "GO", "65": "MT", "66": "MT", "67": "MS", "68": "AC", "69": "RO",
    # Nordeste
    "71": "BA", "73": "BA", "74": "BA", "75": "BA", "77": "BA", "79": "SE",
    "81": "PE", "82": "AL", "83": "PB", "84": "RN", "85": "CE", "86": "PI", "87": "PE", "88": "CE", "89": "PI",
    # Norte / MA
    "91": "PA", "92": "AM", "93": "PA", "94": "PA", "95": "RR", "96": "AP", "97": "AM", "98": "MA", "99": "MA",
}

# State-exclusive citizen service center brands (instantly identify a specific state)
OTHER_STATE_SERVICE_BRANDS: dict[str, list[str]] = {
    "SP": ["poupatempo"],
    "GO": ["vapt vupt"],
    "RS": ["tudo facil"],
    "PE": ["expresso cidadao"],
    "DF": ["na hora df"],
    "BA": ["sac digital ba", "sac bahia"],
}


def extract_brazilian_ddd_states(raw_text: str, norm_url: str = "") -> list[tuple[str, str]]:
    """Extract (ddd, state_uf) pairs from Brazilian phone/WhatsApp/PIX-phone/DDD patterns in text or URLs."""
    text = strip_html(raw_text or "")
    combined = f"{text} {norm_url or ''}"
    found: list[tuple[str, str]] = []
    seen: set[str] = set()

    def _add(ddd: str) -> None:
        uf = BRAZIL_DDD_TO_STATE.get(ddd)
        if uf and ddd not in seen:
            seen.add(ddd)
            found.append((ddd, uf))

    # 1. Explicit "DDD 15" / "DDD: 15" / "DDD (15)"
    for m in re.finditer(r"\bddd\s*[:=-]?\s*\(?(\d{2})\)?(?!\d)", combined, flags=re.IGNORECASE):
        _add(m.group(1))

    # 2. WhatsApp / tel links: wa.me/5515988356377, phone=55159..., +55 15 9...
    for m in re.finditer(
        r"(?:(?:wa\.me/|phone=)(?:\+?55)?|\+55[\s.-]?)\(?(\d{2})\)?[\s.-]?9?\d{4}[\s.-]?\d{4}\b",
        combined,
        flags=re.IGNORECASE,
    ):
        _add(m.group(1))

    # 3. Parenthesized DDD + 8/9-digit Brazilian phone: (15) 98835-6377 or (15) 3222-1234
    for m in re.finditer(r"\((\d{2})\)\s*(?:9\s*\d{4}|\d{4})[\s.-]?\d{4}\b", text):
        _add(m.group(1))

    # 4. Bare Brazilian mobile phone (e.g. "Chave PIX: 15 98835 6377", "15 98835-6377", "15-99999-8888")
    #    Require the 9-digit Brazilian mobile pattern (starts with 9 + 4 digits + 4 digits) so dates/codes never false-trigger!
    for m in re.finditer(r"(?<![0-9.])(\d{2})[\s.-]+9\d{3,4}[\s.-]?\d{4}(?![0-9])", text):
        _add(m.group(1))

    # 5. Unspaced 11-digit mobile number explicitly labeled with PIX / WhatsApp / Tel / Fone / Contato
    for m in re.finditer(
        r"(?:pix|whatsapp|whats|zap|tel(?:efone)?|fone|celular|contato)\s*[:=-]?\s*(?:\+?55\s*)?\(?(\d{2})\)?[\s.-]?9\d{8}\b",
        text,
        flags=re.IGNORECASE,
    ):
        _add(m.group(1))

    return found


def infer_system_state_uf(system) -> str:
    """Resolve explicit system.state_uf OR auto-infer a single Brazilian state UF from URLs (.mg.gov.br),
    system name, description, or keywords (so geographic protection works even if state_uf was left blank!)."""
    raw_state = (getattr(system, "state_uf", "") or "").strip()
    if raw_state:
        uf, _, _ = resolve_state_info(raw_state)
        if uf:
            return uf

    # 1. Check .XX.gov.br domains in urls_json
    try:
        urls = json.loads(getattr(system, "urls_json", "[]") or "[]")
    except json.JSONDecodeError:
        urls = []
    for u in urls:
        m = re.search(r"\.([a-z]{2})\.gov\.br\b", str(u).lower())
        if m and m.group(1).upper() in BRAZIL_STATES:
            return m.group(1).upper()

    # 2. Check explicit state signals in name + description + keywords
    try:
        kws = json.loads(getattr(system, "keywords_json", "[]") or "[]")
    except json.JSONDecodeError:
        kws = []
    blob_raw = " ".join([
        str(getattr(system, "name", "") or ""),
        str(getattr(system, "description", "") or ""),
        " ".join(str(k) for k in kws),
    ])
    blob_norm = normalize_text(blob_raw)
    matched_ufs: list[str] = []
    for uf, info in BRAZIL_STATES.items():
        uf_low = uf.lower()
        hit = False
        if uf == "PA":
            if re.search(r"(?<![a-zà-ÿ])pará(?![a-zà-ÿ])", blob_raw.lower()):
                hit = True
        elif _contains_phrase(blob_norm, info["name"]):
            hit = True
        if not hit and re.search(
            rf"(?<![a-z0-9])(?:detran|cet|see|seduc|sefaz|seplag|governo|gov|estado|portal|cidadao)[-_/\s]?{uf_low}(?![a-z0-9])",
            blob_norm,
        ):
            hit = True
        if not hit and uf == "MG" and any(_contains_phrase(blob_norm, a) for a in ("prodemge", "mg app", "mg cidadao", "governo de minas")):
            hit = True
        if hit and uf not in matched_ufs:
            matched_ufs.append(uf)

    # Only auto-infer when exactly ONE Brazilian state is unambiguously referenced
    if len(matched_ufs) == 1:
        return matched_ufs[0]
    return ""


# Institutional agencies, official apps & major local press anchors per state
STATE_INSTITUTIONAL_ANCHORS: dict[str, list[str]] = {
    "MG": [
        "prodemge", "cet-mg", "cetmg", "detran-mg", "detranmg", "see-mg", "seemg",
        "seplag-mg", "seplagmg", "agencia minas", "agenciaminas", "governo de minas",
        "estado de minas", "em.com.br", "otempo", "o tempo", "itatiaia", "hoje em dia",
        "mg app", "mgapp", "mg cidadao", "cidadao mg", "bhtrans", "pbh", "almg",
        "tjmg", "mpmg", "tce-mg", "tcemg", "copasa", "cemig", "ipsemg",
        "governomg", "educacaomg", "simade", "dedmais",
    ],
}


def resolve_state_info(raw_state: str) -> tuple[str, str, list[str]]:
    """Resolve UF or full state name into (UF, full_name, demonyms)."""
    cleaned = (raw_state or "").strip()
    if not cleaned:
        return "", "", []
    upper = cleaned.upper()
    if upper in BRAZIL_STATES:
        info = BRAZIL_STATES[upper]
        return upper, info["name"], info["demonyms"]
    norm = normalize_text(cleaned)
    for uf, info in BRAZIL_STATES.items():
        if normalize_text(info["name"]) == norm:
            return uf, info["name"], info["demonyms"]
    return "", cleaned, []


def strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = re.sub(r"<[^>]+>", " ", raw)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_text(text: str) -> str:
    clean = strip_html(text or "")
    no_accents = unicodedata.normalize("NFKD", clean).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", no_accents.lower()).strip()


def _tokenize_words(text: str) -> list[str]:
    norm = normalize_text(text)
    return re.findall(r"[a-z0-9][a-z0-9+_-]*", norm)


def _contains_phrase(norm_haystack: str, raw_phrase: str) -> bool:
    phrase = normalize_text(raw_phrase).lstrip("#@").strip()
    if not phrase or len(phrase) < 2:
        return False
    # Exact boundary check; handles symbols like "+" in "ded+"
    escaped = re.escape(phrase)
    # If phrase ends with non-alnum (e.g. "ded+"), don't require \b after "+"
    start_bound = r"(?<![a-z0-9])"
    end_bound = r"(?![a-z0-9])" if phrase[-1].isalnum() else r"(?=\s|$|[.,;:!?)])"
    return re.search(start_bound + escaped + end_bound, norm_haystack) is not None


def _split_compound_keyword(raw_kw: str) -> list[str]:
    """Handle cases where user wrote '#Tag @handle' or 'termo #tag' in one keyword entry."""
    parts = re.split(r"\s+(?=[#@])", raw_kw.strip())
    return [p.strip() for p in parts if p.strip()]


def _token_matches_stem(tok: str, text_tokens: set[str]) -> bool:
    """Match an identity/subject token against normalized text tokens, allowing simple PT-BR singular/plural."""
    t = normalize_text(tok).strip()
    if not t or len(t) < 3:
        return False
    if t in text_tokens:
        return True
    if not t.endswith("s") and f"{t}s" in text_tokens:
        return True
    if t.endswith("s") and len(t) >= 5 and t[:-1] in text_tokens:
        return True
    if t.endswith("ao") and len(t) >= 5 and f"{t[:-2]}oes" in text_tokens:
        return True
    if t.endswith("oes") and len(t) >= 6 and f"{t[:-3]}ao" in text_tokens:
        return True
    return False


def _generate_pt_phrase_variants(phrase: str) -> list[str]:
    """Generate natural Portuguese preposition variants (e.g. 'Portal Cidadão' <-> 'Portal do Cidadão')."""
    clean = (phrase or "").strip()
    variants: list[str] = []
    words = clean.split()
    if len(words) == 2:
        w0_norm = normalize_text(words[0])
        w1_norm = normalize_text(words[1])
        if w0_norm in {"portal", "central", "sistema", "diario", "guia"} and w1_norm not in {"do", "da", "de", "dos", "das"}:
            variants.append(f"{words[0]} do {words[1]}")
            variants.append(f"{words[0]} da {words[1]}")
    elif len(words) == 3 and normalize_text(words[1]) in {"do", "da", "de"}:
        variants.append(f"{words[0]} {words[2]}")
    return variants


def build_system_profile_tokens(system) -> dict[str, Any]:
    """
    Extract structured identity vs context signals from a MonitoredSystem:
    - strong_phrases: distinctive multi-word system names / explicit brand names (e.g. "diario escolar digital", "ded+")
    - short_identity: short or potentially ambiguous aliases (e.g. "ded mais", "ded ia")
    - subject_tokens: distinctive domain words inside compound/descriptive system names (e.g. ["transferencia", "propriedade", "veiculo"])
    - product_domains: subdomains/hosts specific to the system (e.g. "dedmais.educacao.mg.gov.br")
    - org_domains: broader institutional hosts (e.g. "agenciaminas.mg.gov.br", "prodemge.gov.br")
    - context_tokens: domain/subject tokens from description, citizen_area, org & keywords (e.g. "educacao", "escolar", "professores", "minas", "prodemge", "see")
    """
    try:
        raw_keywords = json.loads(system.keywords_json or "[]")
    except json.JSONDecodeError:
        raw_keywords = []
    try:
        raw_urls = json.loads(system.urls_json or "[]")
    except json.JSONDecodeError:
        raw_urls = []

    expanded_keywords: list[str] = []
    for kw in raw_keywords:
        for piece in _split_compound_keyword(str(kw)):
            if piece and piece not in expanded_keywords:
                expanded_keywords.append(piece)

    # Extract system name parts, e.g. "DED+ (Diário Escolar Digital)" or "Portal Cidadão – Transferência de Propriedade de Veículo"
    raw_name = (system.name or "").strip()
    name_parts = [
        p.strip(" ()[]-")
        for p in re.split(r"(?:[()–—|]+|\s+-\s+)", raw_name)
        if p.strip(" ()[]-")
    ]

    strong_phrases: list[str] = []
    short_identity: list[str] = []
    brand_variants: list[str] = []

    # Extract distinctive subject tokens from system.name (e.g. "transferencia", "propriedade", "veiculo")
    state_uf_set = set(BRAZIL_STATES.keys())
    subject_tokens: list[str] = []
    subject_display_words: list[str] = []
    for raw_w in re.findall(r"[A-Za-zÀ-ÿ0-9+]+", raw_name):
        nw = normalize_text(raw_w)
        if (
            len(nw) >= 4
            and nw not in STOPWORDS_PT_EN
            and nw.upper() not in state_uf_set
            and not nw.isdigit()
            and nw not in subject_tokens
        ):
            subject_tokens.append(nw)
            subject_display_words.append(raw_w)

    def _is_generic_umbrella_phrase(norm_phrase: str) -> bool:
        """Return True if every word in phrase is a generic portal/gov word (e.g. 'portal cidadao') AND the system has a specific subject."""
        if not subject_tokens:
            return False
        p_words = [w for w in norm_phrase.split() if len(w) >= 2]
        return bool(p_words) and all(w in STOPWORDS_PT_EN for w in p_words)

    def classify_identity(term: str, is_primary: bool = False):
        clean = term.strip()
        if not clean:
            return
        norm = normalize_text(clean).lstrip("#@").strip()
        if not norm or len(norm) < 3:
            return
        words = norm.split()
        # Umbrella portal names like "Portal Cidadão" on a specific-service system ("Portal Cidadão – Transferência de Veículo")
        # must stay in short_identity so unrelated services on the same portal don't pollute this project.
        if _is_generic_umbrella_phrase(norm):
            if clean not in short_identity:
                short_identity.append(clean)
            return
        # Symbolic brand names like "DED+" or distinctive 3+ word / long phrases are strong
        has_special_brand = "+" in norm and len(norm) >= 4
        if has_special_brand or len(words) >= 3 or (len(words) == 2 and len(norm) >= 13 and is_primary):
            if clean not in strong_phrases:
                strong_phrases.append(clean)
        elif is_primary or len(norm) >= 4:
            if clean not in short_identity:
                short_identity.append(clean)

    for idx_np, np in enumerate(name_parts):
        classify_identity(np, is_primary=True)
        # Add natural PT-BR preposition variants (e.g. "Portal Cidadão" -> "Portal do Cidadão")
        for var in _generate_pt_phrase_variants(np):
            if var not in brand_variants:
                brand_variants.append(var)
            classify_identity(var, is_primary=(idx_np == 0))

    # First few user keywords (non-hashtag or matching name tokens) are identity candidates
    name_tokens = {w for w in _tokenize_words(raw_name) if len(w) >= 3 and w not in STOPWORDS_PT_EN}
    for idx, kw in enumerate(expanded_keywords):
        clean_kw = kw.lstrip("#@").strip()
        kw_words = set(_tokenize_words(clean_kw))
        overlaps_name = bool(kw_words & name_tokens)
        if idx < 6 or overlaps_name or "+" in clean_kw:
            classify_identity(clean_kw, is_primary=(idx < 3 or overlaps_name))

    # Classify URLs into product-specific domains vs broader org domains
    product_domains: list[str] = []
    org_domains: list[str] = []
    for raw_url in raw_urls:
        parsed = urlparse(str(raw_url).strip())
        host = (parsed.netloc or parsed.path).replace("www.", "").strip("/").lower()
        if not host or "." not in host:
            continue
        host_words = set(re.split(r"[.-]+", host)) - GENERIC_HOST_PARTS
        first_label = host.split(".")[0]
        matches_identity = bool(host_words & name_tokens) or any(
            normalize_text(p).replace("+", "mais").replace(" ", "") in first_label
            for p in (strong_phrases + short_identity)
            if len(p) >= 4
        )
        if matches_identity:
            if host not in product_domains:
                product_domains.append(host)
        else:
            if host not in org_domains:
                org_domains.append(host)

    # Geographic scope (explicit state_uf OR auto-inferred from .mg.gov.br / description / keywords!)
    inferred_uf = infer_system_state_uf(system)
    raw_state = (getattr(system, "state_uf", "") or "").strip() or inferred_uf
    raw_muni = (getattr(system, "municipality", "") or "").strip()
    state_uf, state_name, state_demonyms = resolve_state_info(raw_state)

    geo_terms: list[str] = []
    if raw_muni:
        geo_terms.append(raw_muni)
    if state_name:
        geo_terms.append(state_name)
    if state_uf:
        geo_terms.append(state_uf)

    # Extract rich context tokens from description, citizen_area, organization_type, target_audience, keywords, geo
    context_source = " ".join([
        system.description or "",
        system.citizen_area or "",
        system.organization_type or "",
        system.target_audience or "",
        " ".join(geo_terms),
        " ".join(state_demonyms),
        " ".join(expanded_keywords),
    ])
    token_counts: dict[str, int] = {}
    for tok in _tokenize_words(context_source):
        if len(tok) < 3 or tok in STOPWORDS_PT_EN or tok.isdigit():
            continue
        token_counts[tok] = token_counts.get(tok, 0) + 1

    # Also capture important 2-letter Brazilian state/org acronyms if explicitly present (e.g., "mg", "sp", "rj")
    explicit_acronyms = set(re.findall(r"\b(mg|sp|rj|ba|rs|pr|sc|pe|ce|df|go|rn|es|pa|pb|pi|al|se|ma|mt|ms|ro|rr|ac|ap|to|am|sus|mec|see)\b", normalize_text(context_source)))
    if state_uf:
        explicit_acronyms.add(state_uf.lower())

    # Sort context tokens by frequency so most representative terms come first
    ranked_context = [t for t, _ in sorted(token_counts.items(), key=lambda x: (-x[1], -len(x[0])))]
    context_tokens = list(dict.fromkeys(ranked_context[:45] + sorted(explicit_acronyms)))

    # Pick crisp context anchors for search engine queries (prioritize explicit geo + citizen area!)
    query_anchors: list[str] = []
    if raw_muni:
        query_anchors.append(raw_muni)
    if state_name and state_name not in query_anchors:
        query_anchors.append(state_name)
    if state_uf and state_uf not in query_anchors:
        query_anchors.append(state_uf)

    area_clean = (system.citizen_area or "").strip()
    if area_clean and normalize_text(area_clean) not in STOPWORDS_PT_EN and area_clean not in query_anchors:
        query_anchors.append(area_clean)
    # Detect proper nouns / acronyms from description (e.g. "Minas Gerais", "Prodemge", "SEE/MG")
    desc_raw = system.description or ""
    for proper in re.findall(r"\b[A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]+(?:\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]+)?\b", desc_raw):
        norm_p = normalize_text(proper)
        if len(norm_p) >= 4 and norm_p not in STOPWORDS_PT_EN and proper not in query_anchors:
            if not any(norm_p in normalize_text(sp) for sp in strong_phrases):
                query_anchors.append(proper)
        if len(query_anchors) >= 5:
            break
    for tok in ranked_context:
        if len(query_anchors) >= 5:
            break
        if len(tok) >= 5 and not any(tok in normalize_text(a) for a in query_anchors):
            query_anchors.append(tok)

    return {
        "name_parts": name_parts,
        "brand_variants": brand_variants,
        "subject_tokens": subject_tokens,
        "subject_display_words": subject_display_words,
        "strong_phrases": strong_phrases,
        "short_identity": short_identity,
        "product_domains": product_domains,
        "org_domains": org_domains,
        "context_tokens": context_tokens,
        "query_anchors": query_anchors[:4],
        "geo_terms": geo_terms,
        "state_uf": state_uf,
        "state_name": state_name,
        "state_demonyms": state_demonyms,
        "municipality": raw_muni,
        "all_keywords": expanded_keywords,
    }


def build_contextual_search_queries(system, max_queries: int = 6) -> list[tuple[str, str]]:
    """
    Build high-precision, high-recall search queries as (query_string, matched_label) pairs.
    Handles both short branded systems (e.g. 'DED+', 'SIMADE') and compound descriptive systems
    (e.g. 'Portal Cidadão – Transferência de Propriedade de Veículo') without over-quoting.
    """
    profile = build_system_profile_tokens(system)
    anchors = profile["query_anchors"]
    geo_terms = profile.get("geo_terms", [])
    name_parts = profile.get("name_parts", [])
    subject_display = profile.get("subject_display_words", [])

    geo_clause = ""
    if geo_terms:
        formatted_geo = [f'"{g}"' if " " in g else g for g in geo_terms[:3]]
        geo_clause = f" ({' OR '.join(formatted_geo)})"

    anchor_clause = ""
    if anchors:
        formatted = [f'"{a}"' if " " in a else a for a in anchors[:3]]
        anchor_clause = f" ({' OR '.join(formatted)})"

    queries: list[tuple[str, str]] = []
    seen_q: set[str] = set()

    def add_query(q: str, label: str):
        key = q.lower().strip()
        if key and key not in seen_q:
            seen_q.add(key)
            queries.append((q, label))

    # 0. Compound / descriptive system names (e.g. "Portal Cidadão – Transferência de Propriedade de Veículo"):
    #    Prioritize natural unquoted combinations of brand + subject words so news & regional portals match!
    if len(name_parts) >= 2 and len(subject_display) >= 2:
        brand = name_parts[0]
        subj_short = " ".join(subject_display[:3])
        geo_single = geo_terms[0] if geo_terms else ""
        # Natural query combining portal/brand + subject words (e.g. '"Portal Cidadão" Transferência Propriedade Veículo')
        add_query(
            f'"{brand}" {subj_short}' + (f" {geo_single}" if geo_single and geo_single.lower() not in brand.lower() else ""),
            f"{brand} {subj_short}",
        )
        # Variant with PT-BR preposition if available (e.g. '"Portal do Cidadão" Transferência Veículo')
        if profile.get("brand_variants"):
            var0 = profile["brand_variants"][0]
            subj_2 = " ".join([subject_display[0], subject_display[-1]]) if len(subject_display) >= 2 else subj_short
            add_query(
                f'"{var0}" {subj_2}' + (f" {geo_single}" if geo_single else ""),
                f"{var0} {subj_2}",
            )
        # Natural subject-focused query with geo (catches news headlines like "Transferência de veículos online em MG")
        add_query(
            f"{subj_short}{geo_clause}" if geo_clause else f"{subj_short}{anchor_clause}",
            subj_short,
        )

    # 1. Strong phrases (e.g. "Diário Escolar Digital", "DED+") — pair with geo if state/municipality specified!
    for phrase in profile["strong_phrases"][:3]:
        # Skip generic umbrella brand alone if we already built compound brand+subject queries above
        if len(name_parts) >= 2 and len(subject_display) >= 2 and phrase == name_parts[0]:
            continue
        quoted = f'"{phrase}"'
        if geo_clause:
            add_query(f"{quoted}{geo_clause}", phrase)
        elif len(phrase) <= 8 and anchor_clause:
            add_query(f"{quoted}{anchor_clause}", phrase)
        else:
            add_query(quoted, phrase)

    # 2. Short identity aliases (e.g. "DED Mais") ALWAYS anchored to geo/context
    for alias in profile["short_identity"][:2]:
        quoted = f'"{alias}"'
        if anchor_clause:
            add_query(f"{quoted}{anchor_clause}", alias)
        else:
            add_query(quoted, alias)

    # 3. Product-specific domains (e.g. "dedmais.educacao.mg.gov.br")
    for domain in profile["product_domains"][:2]:
        add_query(f'"{domain}"', domain)

    # 4. Institutional domains paired with primary identity (never search a broad news/gov portal bare!)
    primary_terms = (profile["strong_phrases"] + profile["short_identity"])[:2]
    if primary_terms and profile["org_domains"]:
        id_clause = " OR ".join(f'"{t}"' for t in primary_terms)
        for org_dom in profile["org_domains"][:1]:
            add_query(f"site:{org_dom} ({id_clause})", f"{primary_terms[0]} @ {org_dom}")

    return queries[:max_queries]


def _mentions_target_state(
    target_uf: str,
    target_state_name: str,
    target_muni: str,
    target_demonyms: list[str],
    full_text: str,
    norm_url: str,
    norm_author: str = "",
) -> bool:
    """Return True if title, content, URL, or author/handle positively confirms the configured Brazilian state."""
    if not target_uf:
        return False
    uf_low = target_uf.lower()
    hay = f"{full_text} {norm_author}".strip()
    compact_url_author = re.sub(r"[^a-z0-9]", "", f"{norm_url} {norm_author}")

    if target_muni and (_contains_phrase(hay, target_muni) or re.sub(r"[^a-z0-9]", "", normalize_text(target_muni)) in compact_url_author):
        return True
    if target_state_name and _contains_phrase(hay, target_state_name):
        return True
    if uf_low == "mg" and _contains_phrase(hay, "minas"):
        return True
    if (
        _contains_phrase(hay, uf_low)
        or f".{uf_low}.gov.br" in norm_url
        or f"/{uf_low}/" in norm_url
        or re.search(rf"(?:detran|cet|see|seduc|seplag|sefaz|governo|educacao|cidadao|portal|app)[-_/.]?{uf_low}(?![a-z0-9])", hay)
        or re.search(rf"(?:detran|cet|see|seduc|seplag|sefaz|governo|educacao|cidadao|portal){uf_low}\b", compact_url_author)
        or f"{uf_low}app" in compact_url_author
        or f"{uf_low}cidadao" in compact_url_author
    ):
        return True
    if any(_contains_phrase(hay, d) for d in target_demonyms):
        return True
    for anchor in STATE_INSTITUTIONAL_ANCHORS.get(target_uf, []):
        if _contains_phrase(hay, anchor):
            return True
        comp = re.sub(r"[^a-z0-9]", "", normalize_text(anchor))
        if len(comp) >= 5 and comp in compact_url_author:
            return True
    for city in MAJOR_CITIES_BY_STATE.get(target_uf, []):
        if _contains_phrase(hay, city):
            return True
        comp = re.sub(r"[^a-z0-9]", "", city)
        if len(comp) >= 6 and comp in compact_url_author:
            return True
    # Brazilian DDD area code matching target state (e.g., DDD 31..38 -> MG)
    for _ddd, ddd_uf in extract_brazilian_ddd_states(hay, norm_url):
        if ddd_uf == target_uf:
            return True
    return False


def _detect_other_brazilian_state(
    raw_text: str,
    norm_text: str,
    norm_url: str,
    target_uf: str,
    norm_author: str = "",
) -> str | None:
    """If the system belongs to a specific Brazilian state, detect explicit mentions of a DIFFERENT state
    (full state name, demonyms, agency-UF pairs like Detran-SP / Detran-PR, Brazilian DDD area codes like DDD 15,
    state-exclusive service brands like Poupatempo, state URLs, handles, or major cities)."""
    if not target_uf or target_uf not in BRAZIL_STATES:
        return None
    raw_combined = strip_html(f"{raw_text} {norm_author}")
    raw_lower = raw_combined.lower()
    hay = f"{norm_text} {norm_author}".strip()
    compact_url_author = re.sub(r"[^a-z0-9]", "", f"{norm_url} {norm_author}")

    # 0. Check Brazilian phone / WhatsApp / PIX / DDD area codes (e.g. "Chave PIX: 15 98835 6377" -> DDD 15 = São Paulo!)
    for ddd, ddd_uf in extract_brazilian_ddd_states(raw_combined, norm_url):
        if ddd_uf != target_uf and ddd_uf in BRAZIL_STATES:
            return f"{BRAZIL_STATES[ddd_uf]['name']} (DDD {ddd})"

    # 0b. State-exclusive citizen service brands (e.g. Poupatempo -> São Paulo, Vapt Vupt -> Goiás)
    for brand_uf, brand_list in OTHER_STATE_SERVICE_BRANDS.items():
        if brand_uf == target_uf:
            continue
        for bname in brand_list:
            if _contains_phrase(hay, bname):
                return f"{BRAZIL_STATES[brand_uf]['name']} ({bname})"

    for uf, info in BRAZIL_STATES.items():
        if uf == target_uf:
            continue
        uf_low = uf.lower()
        if uf == "PA":
            # Avoid matching the Portuguese preposition "para" after accent stripping
            if re.search(r"(?<![a-zà-ÿ])pará(?![a-zà-ÿ])", raw_lower):
                return info["name"]
        else:
            state_name = normalize_text(info["name"])
            if _contains_phrase(hay, state_name):
                return info["name"]
        for dem in info["demonyms"]:
            if _contains_phrase(hay, dem):
                return info["name"]
        # Agency / government / portal + UF pattern (e.g. "Detran-SP", "Detran PR", "detranba", "SEDUC-CE")
        if re.search(
            rf"(?<![a-z0-9])(?:detran|cet|ciretran|see|seduc|sefaz|seplag|governo|gov|estado|prefeitura|portal|cidadao)[-_/\s]?{uf_low}(?![a-z0-9])",
            hay,
        ):
            return info["name"]
        # Explicit uppercase/bracketed UF marker in raw text (e.g. "- SP", "/PR", "(BA)", "em SP")
        if re.search(rf"(?:[-/(\[]\s*{uf}\s*[)\]]?(?![A-Za-z])|\b(?:em|no|na|do|da)\s+{uf}\b)", raw_combined):
            return info["name"]
        # URL path segment / gov domain / handle suffix like /rn/noticia/, .pr.gov.br, @detransp
        if (
            f"/{uf_low}/" in norm_url
            or f".{uf_low}.gov.br" in norm_url
            or re.search(rf"(?:detran|ciretran|governo|seduc|sefaz|portal|cidadao){uf_low}(?![a-z0-9])", compact_url_author)
        ):
            return info["name"]
        # Major unambiguous cities of other states
        for city in MAJOR_CITIES_BY_STATE.get(uf, []):
            if _contains_phrase(hay, city):
                return info["name"]
            comp = re.sub(r"[^a-z0-9]", "", city)
            if len(comp) >= 7 and comp in compact_url_author:
                return info["name"]
    return None


def evaluate_mention_relevance(
    system,
    title: str,
    content: str,
    url: str = "",
    matched_keyword: str = "",
    author: str = "",
) -> tuple[bool, float, str]:
    """
    Evaluate whether a collected mention actually refers to the monitored system AND belongs to its
    configured geographic jurisdiction (e.g., Minas Gerais / MG).
    Returns (is_relevant, relevance_score 0.0..1.0, reason).
    """
    profile = build_system_profile_tokens(system)
    norm_title = normalize_text(title)
    norm_content = normalize_text(content)
    norm_author = normalize_text((author or "").replace("_", " ").replace("-", " ").replace(".", " "))
    norm_url = (url or "").lower()
    full_text = f"{norm_title} {norm_content}"
    text_tokens = set(_tokenize_words(f"{full_text} {norm_author}"))

    # 1. Direct product domain match in URL or text -> guaranteed relevant
    for dom in profile["product_domains"]:
        if dom in norm_url or dom in full_text:
            return True, 1.0, f"Domínio oficial do sistema encontrado ({dom})."

    # 2. Check target geographic match (State / Municipality / MG cities & institutions) and out-of-state conflict
    target_uf = profile.get("state_uf", "")
    target_state_name = profile.get("state_name", "")
    target_muni = profile.get("municipality", "")
    target_demonyms = profile.get("state_demonyms", [])

    mentions_target_geo = _mentions_target_state(
        target_uf=target_uf,
        target_state_name=target_state_name,
        target_muni=target_muni,
        target_demonyms=target_demonyms,
        full_text=full_text,
        norm_url=norm_url,
        norm_author=norm_author,
    )

    if target_uf and not mentions_target_geo:
        other_state = _detect_other_brazilian_state(
            f"{title} {content}", full_text, norm_url, target_uf, norm_author=norm_author
        )
        if other_state:
            return (
                False,
                0.15,
                f"Conteúdo refere-se a outro estado ({other_state}), fora da jurisdição configurada ({target_state_name or target_uf}).",
            )

    # 3. Check strong identity phrase hits (exact boundary match)
    strong_hits = [p for p in profile["strong_phrases"] if _contains_phrase(full_text, p)]
    short_hits = [p for p in profile["short_identity"] if _contains_phrase(full_text, p)]

    # 4. Count domain/context token overlap
    context_set = set(profile["context_tokens"])
    context_hits = sorted(text_tokens & context_set)
    geo_bonus = 0.08 if mentions_target_geo else 0.0

    # Determine if the system uses a descriptive/generic service name (e.g. "Portal Cidadão – Transferência de Propriedade de Veículo")
    # vs a unique coined brand/acronym (e.g. "DED+", "SIMADE").
    # When a Brazilian state (e.g. MG) is configured AND the match is NOT a unique coined brand/domain,
    # require positive confirmation of the target state so nationwide/other-state posts never leak in!
    name_parts = profile.get("name_parts", [])
    subject_tokens = profile.get("subject_tokens", [])
    is_descriptive_service = len(name_parts) >= 2 and len(subject_tokens) >= 2 and not any("+" in p for p in profile["strong_phrases"])

    # Unambiguous multi-word phrase (e.g., "Diário Escolar Digital", "Minha Escola MG") in title/content
    long_strong_hits = [p for p in strong_hits if len(normalize_text(p).split()) >= 2 and len(normalize_text(p)) >= 12]
    if long_strong_hits:
        if target_uf and is_descriptive_service and not mentions_target_geo:
            return (
                False,
                0.25,
                f"Conteúdo cita '{long_strong_hits[0]}' sem comprovar vínculo com {target_state_name or target_uf}.",
            )
        score = min(1.0, 0.85 + geo_bonus + 0.03 * len(context_hits))
        return True, round(score, 2), f"Nome oficial encontrado: {long_strong_hits[0]}."

    # Symbolic short brand name (e.g., "DED+") requires exact match + at least 1 context hit
    if strong_hits and len(context_hits) >= 1:
        score = min(0.98, 0.72 + geo_bonus + 0.05 * len(context_hits))
        return True, round(score, 2), f"Sigla/marca '{strong_hits[0]}' confirmada com contexto ({', '.join(context_hits[:3])})."

    # Short/ambiguous alias (e.g., "DED Mais" or umbrella "Portal Cidadão") requires context confirmation.
    # For compound service names (e.g., "Portal Cidadão – Transferência de Propriedade de Veículo"),
    # require BOTH at least 1 subject word hit AND target-state confirmation when state_uf is set!
    subject_hits = [t for t in subject_tokens if _token_matches_stem(t, text_tokens)]
    if short_hits and (len(context_hits) >= 2 or (mentions_target_geo and len(context_hits) >= 1)):
        non_umbrella_short = [
            s for s in short_hits
            if not all(w in STOPWORDS_PT_EN for w in normalize_text(s).split() if len(w) >= 2)
        ]
        if non_umbrella_short or not subject_tokens or len(subject_hits) >= 1:
            if target_uf and (is_descriptive_service or not non_umbrella_short) and not mentions_target_geo:
                return (
                    False,
                    0.25,
                    f"Termo '{short_hits[0]}' sem confirmação de vínculo com {target_state_name or target_uf}.",
                )
            score = min(0.92, 0.60 + geo_bonus + 0.05 * len(context_hits))
            return True, round(score, 2), f"Termo '{short_hits[0]}' confirmado com contexto ({', '.join(context_hits[:3])})."

    # 4b. Compound/descriptive system names (e.g. "Portal Cidadão – Transferência de Propriedade de Veículo"):
    #     Allow flexible natural phrasing (e.g. "transferência de veículos pelo Portal do Cidadão" or "transferência digital de veículos em MG")
    #     STRICTLY requiring target-state confirmation whenever state_uf is configured!
    if len(subject_tokens) >= 2:
        brand_hit = bool(strong_hits or short_hits) or any(
            _contains_phrase(full_text, v) for v in profile.get("brand_variants", [])
        )
        digital_or_portal_signal = any(
            w in text_tokens for w in ("portal", "cidadao", "digital", "online", "aplicativo", "app", "sistema", "detran", "cet", "gov", "mg")
        )
        if len(subject_hits) >= 2:
            if target_uf and not mentions_target_geo:
                return (
                    False,
                    0.25,
                    f"Assunto compatível ({', '.join(subject_hits[:3])}), mas sem confirmação de que pertence a {target_state_name or target_uf}.",
                )
            if brand_hit or mentions_target_geo or (len(context_hits) >= 1 and digital_or_portal_signal):
                score = min(0.95, 0.72 + geo_bonus + 0.05 * len(subject_hits) + 0.03 * len(context_hits))
                return (
                    True,
                    round(score, 2),
                    f"Tema principal do sistema confirmado em {target_state_name or target_uf or 'jurisdição alvo'} ({', '.join(subject_hits[:3])}).",
                )

    # Special case: explicit matched_keyword found literally + strong context (>= 3 distinct domain tokens)
    if matched_keyword and _contains_phrase(full_text, matched_keyword) and len(context_hits) >= 3:
        if target_uf and is_descriptive_service and not mentions_target_geo:
            return (
                False,
                0.25,
                f"Palavra-chave '{matched_keyword}' sem comprovação de vínculo com {target_state_name or target_uf}.",
            )
        score = min(0.85, 0.55 + geo_bonus + 0.04 * len(context_hits))
        return True, round(score, 2), f"Palavra-chave '{matched_keyword}' com forte aderência de contexto ({', '.join(context_hits[:4])})."

    return (
        False,
        round(min(0.35, 0.08 * len(context_hits)), 2),
        "Conteúdo sem correspondência clara com o nome, domínio ou contexto do sistema.",
    )


SPAM_COMMENT_PATTERNS = [
    r"aumente\s+o\s+seu\s+engajamento",
    r"marque\s+\d+\s+amigos",
    r"conhe[cç]a\s+nossos\s+p[ae]rceiros",
    r"publique\s+essa\s+postagem\s+no\s+seu\s+stories",
    r"ganhe\s+seguidores",
    r"renda\s+extra\s+(no\s+link|na\s+bio)",
    r"chama\s+no\s+direct\s+para\s+ganhar",
    r"sigam\s+meu\s+perfil",
]


def is_spam_comment(text: str) -> bool:
    """Detect obvious engagement-bait / bot spam comments on social posts."""
    norm = normalize_text(text)
    if not norm:
        return False
    return any(re.search(pat, norm) for pat in SPAM_COMMENT_PATTERNS)


# Signals that a comment is actually talking about the software/digital tool/service itself
SOFTWARE_OR_TOOL_PATTERNS = [
    r"\b(?:app|aplicativo|sistema|plataforma|portal|site|ferramenta|software|programa|tecnologia)\b",
    r"\b(?:login|senha|acesso|acessar|entrar|cadastro|cadastrar|atualiza[cç][aã]o|vers[aã]o)\b",
    r"\b(?:tela|menu|bot[aã]o|interface|usabilidade|navega[cç][aã]o|suporte|instabilidade)\b",
    r"\b(?:lento|lentid[aã]o|trava|travando|erro|erros|bug|bugs|falha|fora\s+do\s+ar|caiu|n[aã]o\s+funciona|funciona|carrega)\b",
    r"\b(?:intelig[eê]ncia\s+artificial|ia|automati[cz]|digital|papel|online|internet)\b",
    r"\b(?:di[aá]rio|chamada|frequ[eê]ncia|boletim|registro|planejamento|aula|aulas|prova|provas|atividade|atividades)\b",
    r"\b(?:prodemge|extin[cç][aã]o\s+da\s+profiss[aã]o|substituir\s+professor|execu[cç][aã]o\s+do\s+trabalho)\b",
]

# Common off-topic public-sector / political / HR grievances posted on government accounts
# that have nothing to do with the monitored digital system unless the system/tool is also mentioned.
OFF_TOPIC_COMMENT_PATTERNS = [
    r"\bpiso\s+salarial\b",
    r"\bpagamento\s+do\s+piso\b",
    r"\b(?:sal[aá]rio|sal[aá]rios|reajuste\s+salarial|aumento\s+salarial|d[eé]cimo\s+terceiro|13[ºo])\b",
    r"\b(?:aux[ií]lio\s+alimenta[cç][aã]o|vale\s+alimenta[cç][aã]o|vale\s+transporte|ipsemg|atendimento\s+m[eé]dico)\b",
    r"\b(?:saneamento\s+b[aá]sico|asfalto|buraco\s+na\s+rua|merenda|transporte\s+escolar|alunos\s+tea)\b",
    r"\b(?:concurso\s+p[uú]blico|designa[cç][aã]o|convoca[cç][aã]o|contrata[cç][aã]o\s+tempor[aá]ria|f[eé]rias\s+pr[eê]mio|aposentadoria)\b",
    r"\b(?:greve|sindicato|elei[cç][aã]o|elei[cç][oõ]es|governador|deputado|prefeito|vereador|partido)\b",
    r"\b(?:fundo\s+espec[ií]fico|rateio\s+do\s+fundeb|repassar\s+o\s+fundeb|n[aã]o\s+pagar)\b",
]


def evaluate_comment_relevance(system, comment_text: str) -> tuple[bool, str]:
    """
    Filter social-media comments collected under a relevant post so only comments that
    actually evaluate or discuss the monitored system/software are kept.
    Rejects:
      1. Bot/engagement spam.
      2. Pure emojis or ultra-short vague reactions without actionable feedback (e.g. 'Sério ?', 'É pra rir?', '👏👏').
      3. Off-topic political/labor/salary hijacking comments (e.g. 'piso salarial', 'saneamento básico')
         that do NOT mention the system or any software/tool/AI aspect.
    """
    raw = (comment_text or "").strip()
    if is_spam_comment(raw):
        return False, "Comentário identificado como spam/isca de engajamento."

    norm = normalize_text(raw)
    letters_only = re.sub(r"[^a-z]", "", norm)
    words = [w for w in re.findall(r"[a-z0-9+]+", norm) if len(w) >= 2]

    # Reject pure emojis or empty text
    if len(letters_only) < 4:
        return False, "Comentário contém apenas emojis ou texto vazio (sem opinião analisável sobre o sistema)."

    # Check explicit mention of the monitored system (strong phrases / short identity)
    mentions_system = False
    if system is not None:
        profile = build_system_profile_tokens(system)
        id_terms = profile.get("strong_phrases", []) + profile.get("short_identity", [])
        mentions_system = any(_contains_phrase(norm, term) for term in id_terms)
        # Also catch bare acronym like "ded" when the system name starts with "DED+"
        if not mentions_system:
            for term in id_terms:
                base = normalize_text(term).rstrip("+").strip()
                if len(base) >= 3 and re.search(rf"(?<![a-z0-9]){re.escape(base)}(?![a-z0-9])", norm):
                    mentions_system = True
                    break

    mentions_tool = any(re.search(pat, norm) for pat in SOFTWARE_OR_TOOL_PATTERNS)

    # Reject ultra-short ambiguous exclamations (e.g. "Sério ?", "É pra rir?", "Absurdo!") unless they mention the system/tool
    if (len(letters_only) < 12 or len(words) <= 2) and not (mentions_system or mentions_tool):
        return False, "Comentário muito curto/vago sem referência clara ao sistema."

    # Reject off-topic government/salary/HR hijacking comments when they don't mention the system or software/tool
    has_off_topic = any(re.search(pat, norm) for pat in OFF_TOPIC_COMMENT_PATTERNS)
    if has_off_topic and not (mentions_system or mentions_tool):
        return (
            False,
            "Comentário fora de escopo (reclamação geral trabalhista/política/serviço alheio, sem relação direta com o sistema).",
        )

    return True, "OK"


def is_app_store_url(url: str) -> bool:
    low = (url or "").strip().lower()
    return any(dom in low for dom in ("play.google.com", "apps.apple.com", "itunes.apple.com"))


def system_explicitly_owns_app_store_url(system, url: str) -> tuple[bool, str]:
    """Return True ONLY if system registers this exact Google Play package ID or Apple App ID."""
    if system is None:
        return False, "Sistema não informado."
    raw_urls: list[str] = []
    gp_field = (getattr(system, "google_play_url", "") or "").strip()
    ap_field = (getattr(system, "apple_store_url", "") or "").strip()
    if gp_field:
        raw_urls.append(gp_field)
    if ap_field:
        raw_urls.append(ap_field)
    try:
        raw_urls.extend(str(u) for u in json.loads(system.urls_json or "[]") if str(u).strip())
    except json.JSONDecodeError:
        pass

    low_url = (url or "").strip().lower()
    has_any_store_url = False
    for u in raw_urls:
        u_low = str(u).strip().lower()
        if not u_low:
            continue
        if is_app_store_url(u_low):
            has_any_store_url = True
        if "play.google.com/store/apps/details" in u_low and "play.google.com/store/apps/details" in low_url:
            m1 = re.search(r"[?&]id=([a-z0-9._-]+)", u_low)
            m2 = re.search(r"[?&]id=([a-z0-9._-]+)", low_url)
            if m1 and m2 and m1.group(1) == m2.group(1):
                return True, f"App explicitamente vinculado nas URLs do sistema ({m1.group(1)})."
        if ("apps.apple.com" in u_low or "itunes.apple.com" in u_low) and (
            "apps.apple.com" in low_url or "itunes.apple.com" in low_url
        ):
            m1 = re.search(r"/id(\d{6,15})", u_low)
            m2 = re.search(r"/id(\d{6,15})", low_url)
            if m1 and m2 and m1.group(1) == m2.group(1):
                return True, f"App explicitamente vinculado nas URLs do sistema (id{m1.group(1)})."

    if not has_any_store_url:
        return (
            False,
            f"O sistema '{system.name}' não possui link da Google Play ou Apple App Store cadastrado.",
        )
    return (
        False,
        f"Link de loja de apps ({url[:80]}) não corresponde ao aplicativo oficial cadastrado para '{system.name}'.",
    )


def _extract_primary_name_variants(system) -> tuple[list[str], list[str]]:
    """Return (phrase_variants, compact_slug_variants) derived strictly from system.name."""
    raw_name = (getattr(system, "name", "") or "").strip()
    parts = [p.strip(" ()[]-") for p in re.split(r"[()–—|]+", raw_name) if len(p.strip(" ()[]-")) >= 3]
    phrases: list[str] = []
    slugs: list[str] = []
    for p in parts:
        norm_p = normalize_text(p)
        if len(norm_p) >= 3 and p not in phrases:
            phrases.append(p)
        # Also strip trailing Brazilian UF for multi-word names (e.g. "Minha Escola MG" -> "Minha Escola")
        words = norm_p.split()
        if len(words) >= 3 and words[-1].upper() in BRAZIL_STATES:
            core = " ".join(words[:-1])
            if len(core) >= 8 and core not in phrases:
                phrases.append(core)
        compact = re.sub(r"[^a-z0-9]", "", norm_p.replace("+", "mais"))
        if len(compact) >= 6 and compact not in slugs:
            slugs.append(compact)
    return phrases, slugs


def is_about_another_monitored_system(
    system,
    other_systems: list[Any] | None,
    title: str,
    url: str,
) -> tuple[bool, str]:
    """
    Prevent cross-system pollution when an agency monitors multiple systems (e.g. SIMADE + Minha Escola MG + DED+).
    If the mention's TITLE or URL explicitly identifies another monitored system as its primary subject
    and does NOT mention the target system in the TITLE or URL, reject it for the target system!
    """
    if not system or not other_systems:
        return False, ""

    title_norm = normalize_text(title or "")
    url_norm = normalize_text((url or "").replace("-", " ").replace("_", " ").replace("/", " "))
    url_compact = re.sub(r"[^a-z0-9]", "", (url or "").lower())
    title_and_url = f"{title_norm} {url_norm}"

    own_phrases, own_slugs = _extract_primary_name_variants(system)
    mentions_own_in_title_or_url = any(_contains_phrase(title_and_url, p) for p in own_phrases) or any(
        sl in url_compact for sl in own_slugs
    )
    if mentions_own_in_title_or_url:
        return False, ""

    for sibling in other_systems:
        if getattr(sibling, "id", None) == getattr(system, "id", None):
            continue
        sib_phrases, sib_slugs = _extract_primary_name_variants(sibling)
        # Check if sibling's exact product domain is in URL
        sib_profile = build_system_profile_tokens(sibling)
        if any(dom in (url or "").lower() for dom in sib_profile.get("product_domains", [])):
            return (
                True,
                f"Link pertence diretamente ao domínio/app de outro sistema monitorado ('{sibling.name}'), não a '{system.name}'.",
            )
        matches_sibling = any(_contains_phrase(title_and_url, p) for p in sib_phrases) or any(
            sl in url_compact for sl in sib_slugs
        )
        if matches_sibling:
            return (
                True,
                f"Título/link tem como assunto principal outro sistema monitorado ('{sibling.name}'), não '{system.name}'.",
            )

    return False, ""


def is_app_title_matching_system(
    app_title: str,
    app_context: str,
    app_url: str,
    system,
) -> tuple[bool, str]:
    """
    Strictly verify that a mobile app on Google Play / Apple App Store ACTUALLY IS the monitored system,
    not merely another app whose description mentions integration with the system (e.g. SIMADE mentioned
    inside Minha Escola MG's Play Store description!).
    """
    if system is None:
        return False, "Sistema não informado."

    # 1. If the exact Play Store package ID or Apple App ID is explicitly listed in system.urls_json -> trust it!
    try:
        raw_urls = json.loads(system.urls_json or "[]")
    except json.JSONDecodeError:
        raw_urls = []
    low_url = (app_url or "").lower()
    for u in raw_urls:
        u_low = str(u).strip().lower()
        if not u_low:
            continue
        if "play.google.com/store/apps/details" in u_low and "play.google.com/store/apps/details" in low_url:
            m1 = re.search(r"[?&]id=([a-z0-9._-]+)", u_low)
            m2 = re.search(r"[?&]id=([a-z0-9._-]+)", low_url)
            if m1 and m2 and m1.group(1) == m2.group(1):
                return True, f"App explicitamente vinculado nas URLs do sistema ({m1.group(1)})."
        if ("apps.apple.com" in u_low or "itunes.apple.com" in u_low) and (
            "apps.apple.com" in low_url or "itunes.apple.com" in low_url
        ):
            m1 = re.search(r"/id(\d{6,15})", u_low)
            m2 = re.search(r"/id(\d{6,15})", low_url)
            if m1 and m2 and m1.group(1) == m2.group(1):
                return True, f"App explicitamente vinculado nas URLs do sistema (id{m1.group(1)})."

    # 2. Otherwise, require STRICT match against system.name inside the APP TITLE ITSELF (never description!)
    raw_name = (system.name or "").strip()
    name_parts = [p.strip(" ()[]-") for p in re.split(r"[()–—|]+", raw_name) if p.strip(" ()[]-")]
    if not name_parts:
        return False, "Nome do sistema vazio."

    # Clean store suffixes like " - Apps on Google Play" or " na App Store"
    clean_title = re.sub(
        r"\s*[-–|]\s*(?:apps?\s+on\s+google\s+play|google\s+play|na\s+app\s+store|app\s+store).*$",
        "",
        app_title or "",
        flags=re.IGNORECASE,
    ).strip()
    norm_title = normalize_text(clean_title)
    if not norm_title:
        return False, "Título do aplicativo vazio."

    matched_name_part = ""
    for part in name_parts:
        norm_part = normalize_text(part)
        if len(norm_part) < 3:
            continue
        # Full phrase match in app title (e.g. "minha escola mg" or "simade" or "ded+")
        if _contains_phrase(norm_title, part):
            matched_name_part = part
            break
        # Also allow matching multi-word core without trailing state UF if state is verified below
        words = norm_part.split()
        if len(words) >= 3 and words[-1].upper() in BRAZIL_STATES:
            core = " ".join(words[:-1])
            if len(core) >= 8 and _contains_phrase(norm_title, core):
                matched_name_part = core
                break

    if not matched_name_part:
        return (
            False,
            f"O aplicativo '{clean_title}' não corresponde ao nome do sistema '{raw_name}' (não associar apps de outros sistemas).",
        )

    # 3. Geographic / state verification so an app from another Brazilian state is never linked
    profile = build_system_profile_tokens(system)
    target_uf = profile.get("state_uf", "")
    target_state = profile.get("state_name", "")
    target_muni = profile.get("municipality", "")
    target_demonyms = profile.get("state_demonyms", [])

    combined_raw = f"{clean_title} {app_context or ''}"
    combined_norm = normalize_text(combined_raw)

    if target_uf:
        has_target_geo = (
            _contains_phrase(combined_norm, target_uf)
            or (bool(target_state) and _contains_phrase(combined_norm, target_state))
            or (bool(target_muni) and _contains_phrase(combined_norm, target_muni))
            or any(_contains_phrase(combined_norm, d) for d in target_demonyms)
            or f".{target_uf.lower()}." in low_url
            or f"_{target_uf.lower()}" in low_url
        )
        other_state = _detect_other_brazilian_state(combined_raw, combined_norm, low_url, target_uf)
        if other_state and not has_target_geo:
            return False, f"Aplicativo pertence a outro estado ({other_state}), diferente de {target_state or target_uf}."
        # For short/single-word names, also require target state confirmation in title/developer/desc
        if len(normalize_text(matched_name_part).split()) == 1 and not has_target_geo:
            return (
                False,
                f"Aplicativo '{clean_title}' não confirma vinculação com {target_state or target_uf} (risco de homônimo).",
            )

    return True, f"Aplicativo '{clean_title}' confirmado para '{raw_name}'."


def is_corrupted_search_snippet(title: str, content: str) -> bool:
    """
    Detect search-engine HTML scraping glitches (e.g. DDGS gluing 3-7 different results
    into a single title/snippet attached to the first URL).
    """
    raw_title = (title or "").strip()
    raw_content = (content or "").strip()

    # 1. Multiple platform suffixes glued in title (e.g. "... - Facebook... - Facebook")
    if raw_title.lower().count("facebook") >= 2:
        return True
    if raw_title.lower().count("instagram") >= 2:
        return True

    # 2. Ellipsis or platform word glued directly to the next title without whitespace
    if re.search(r"\.\.\.[A-ZÁÉÍÓÚÂÊÔÃÕÇ0-9]", raw_title):
        return True
    if re.search(r"(?:Facebook|Instagram|YouTube)[A-ZÁÉÍÓÚÂÊÔÃÕÇ]", raw_title):
        return True
    if re.search(r"\| Facebook.*\| Facebook", raw_title):
        return True

    # 3. Multiple search-result date prefixes glued inside a single snippet body
    en_dates = re.findall(
        r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2},\s+20\d{2}\s*[·•-]",
        raw_content,
    )
    if len(en_dates) >= 2:
        return True

    pt_dates = re.findall(
        r"\b\d{1,2}\s+de\s+[a-zçãéíóú]+\.?\s+de\s+20\d{2}\s*[·•-]",
        raw_content.lower(),
    )
    if len(pt_dates) >= 2:
        return True

    return False


def is_specific_social_permalink(url: str, platform: str) -> bool:
    """
    For social networks discovered via web search, require a direct permalink to a
    specific post/video/reel rather than a generic profile or group homepage.
    """
    raw = (url or "").strip()
    if not raw:
        return False
    low = raw.lower()
    parsed = urlparse(low)
    path = (parsed.path or "").strip("/")

    if platform == "facebook":
        if any(
            marker in low
            for marker in (
                "/posts/",
                "/permalink/",
                "/videos/",
                "/reel/",
                "/photo",
                "/watch",
                "story.php",
                "permalink.php",
                "pfbid",
            )
        ):
            return True
        return False

    if platform == "instagram":
        return any(marker in low for marker in ("/p/", "/reel/", "/reels/", "/tv/"))

    if platform == "youtube":
        return "watch?v=" in low or "/shorts/" in low or "youtu.be/" in low

    if platform == "x":
        return "/status/" in low

    return bool(path) or bool(parsed.netloc)


def evaluate_mention_quality(
    source_connector: str,
    platform: str,
    content_type: str,
    title: str,
    content: str,
    url: str,
    system=None,
    other_systems: list[Any] | None = None,
) -> tuple[bool, str]:
    """
    Verify data provenance & integrity before saving or keeping a mention:
    - Rejects bot/engagement spam comments.
    - Strictly blocks ANY Google Play / Apple App Store URL or review unless the system
      explicitly registers that exact app URL in system.urls_json.
    - Prevents cross-system pollution (e.g. a Minha Escola MG article/app leaking into SIMADE).
    - Rejects corrupted multi-result search-engine concatenations.
    - Rejects generic non-permalink social pages from web search.
    - Rejects Facebook/Instagram web-search sidebar leaks where the post title/URL is
      actually about a completely different topic.
    """
    if system is not None and (
        platform == "app_store" or source_connector == "app_stores" or is_app_store_url(url)
    ):
        ok_store, store_reason = system_explicitly_owns_app_store_url(system, url)
        if not ok_store:
            return False, store_reason

    if system is not None and other_systems and source_connector != "portal_cidadao":
        is_other, other_reason = is_about_another_monitored_system(system, other_systems, title, url)
        if is_other:
            return False, other_reason

    if content_type == "comment":
        ok_comment, comment_reason = evaluate_comment_relevance(system, content or title)
        if not ok_comment:
            return False, comment_reason

    if source_connector in {"open_web_social", "gemini_web"}:
        if is_corrupted_search_snippet(title, content):
            return False, "Trecho de buscador corrompido (múltiplos resultados concatenados em um só registro)."

        if platform in {"facebook", "instagram", "youtube", "x"} and not is_specific_social_permalink(url, platform):
            return False, f"Link genérico de perfil/grupo no {platform} (sem URL direta da publicação)."

        # Facebook pages often render unrelated recent/sidebar posts in search snippets.
        # Require the monitored system identity to appear in the Facebook post TITLE or URL slug itself.
        # On Instagram, specific permalinks (/p/, /reel/) have random shortcodes and short author-only titles,
        # so the system name/subject legitimately lives in the caption (content) as well.
        if platform == "facebook" and system is not None:
            profile = build_system_profile_tokens(system)
            id_terms = profile.get("strong_phrases", []) + profile.get("short_identity", []) + profile.get("brand_variants", [])
            title_and_url = normalize_text(f"{title} {url.replace('-', ' ').replace('_', ' ')}")
            title_tokens = set(_tokenize_words(title_and_url))
            subject_tokens = profile.get("subject_tokens", [])
            has_subject_in_title = len(subject_tokens) >= 2 and sum(
                1 for t in subject_tokens if _token_matches_stem(t, title_tokens)
            ) >= 2
            has_id_in_title_or_url = any(_contains_phrase(title_and_url, term) for term in id_terms) or has_subject_in_title
            if not has_id_in_title_or_url:
                return (
                    False,
                    f"Trecho de busca no {platform} sem menção ao sistema no título/link (risco de vazamento de barra lateral/outro post).",
                )
        elif platform == "instagram" and system is not None:
            profile = build_system_profile_tokens(system)
            id_terms = profile.get("strong_phrases", []) + profile.get("short_identity", []) + profile.get("brand_variants", [])
            full_ig = normalize_text(f"{title} {content} {url.replace('-', ' ').replace('_', ' ')}")
            ig_tokens = set(_tokenize_words(full_ig))
            subject_tokens = profile.get("subject_tokens", [])
            has_subject = len(subject_tokens) >= 2 and sum(
                1 for t in subject_tokens if _token_matches_stem(t, ig_tokens)
            ) >= 2
            has_id = any(_contains_phrase(full_ig, term) for term in id_terms)
            if not (has_id or has_subject):
                return (
                    False,
                    "Post do Instagram sem menção ao nome ou tema principal do sistema na legenda/título.",
                )

    return True, "OK"
