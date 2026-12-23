"""Asistentes RAG de KAVANA Steelworks (patrón RouteAI, portado a Python).

Dos bots sobre el MISMO corpus (documentación real del repo):
- ask: bot de USUARIO. Explica el producto y su uso desde la perspectiva del
  operario/supervisor (qué es, cómo se usa, qué flujos hay).
- ask-tech: bot TÉCNICO para reclutadores. Responde arquitectura, decisiones
  (ADRs), tests, seguridad y limitaciones con tono de entrevista técnica.

Regla de honestidad (no negociable): solo responde con lo documentado; si la
pregunta no está en el corpus, lo dice y remite a Jorge. Nunca inventa.

Búsqueda TF-IDF en memoria (sin embeddings ni coste). LLM vía OpenRouter.
El corpus se copia al contenedor en el build (Dockerfile COPY docs/).
"""

import logging
import math
import os
import re
import time
import unicodedata
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

# En local: la raíz del repo (backend/app/services -> repo). En producción:
# /docs (el Dockerfile copia README/SECURITY/docs allí) señalado por env.
REPO_ROOT = Path(os.getenv("STEELWORKS_DOCS_ROOT") or Path(__file__).resolve().parents[3])

# Política Kavana (T-061): solo modelos gratuitos de OpenRouter (sufijo ":free"),
# con hasta 3 de respaldo. Misma lista que el panel de ODOO_CRM.
MODELOS_GRATIS_POR_DEFECTO = (
    "nvidia/nemotron-3.5-lightning:free",
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "google/gemma-4-31b-it:free",
)
MAX_MODELOS_POR_PREGUNTA = 5


def modelos_gratis() -> list[str]:
    """Modelos configurados (si son :free) seguidos de los de por defecto; nunca de pago."""
    candidatos = [
        os.getenv("ASSISTANT_MODEL_FREE", ""),
        os.getenv("ASSISTANT_MODEL_PRO", ""),
        *MODELOS_GRATIS_POR_DEFECTO,
    ]
    lista: list[str] = []
    for m in candidatos:
        m = m.strip()
        if m.endswith(":free") and m not in lista:
            lista.append(m)
    return lista[:MAX_MODELOS_POR_PREGUNTA]

# Protección del asistente público (decisión Jorge 2026-09-01):
# - por IP: 15 preguntas / día (evita el abuso de coste con DeepSeek)
# - longitud: 500 caracteres por pregunta (validada también en el router)
MAX_PREGUNTAS_DIA_POR_IP = 15
_preguntas_ip: dict[str, int] = {}  # "fecha|ip" -> contador


class RateLimitExceeded(Exception):
    pass


def enforce_rate_limit(ip: str) -> None:
    hoy = time.strftime("%Y-%m-%d")
    clave = f"{hoy}|{ip}"
    contador = _preguntas_ip.get(clave, 0)
    if contador >= MAX_PREGUNTAS_DIA_POR_IP:
        raise RateLimitExceeded(
            "Has alcanzado el límite de preguntas de hoy (15 por visitante). Vuelve mañana."
        )
    _preguntas_ip[clave] = contador + 1
    # Limpieza perezosa: borrar entradas de días anteriores (máx ~1k entradas)
    if len(_preguntas_ip) > 1000:
        for k in [k for k in _preguntas_ip if not k.startswith(hoy)]:
            del _preguntas_ip[k]


# ---------------------------------------------------------------- corpus


def _fuentes_corpus() -> list[str]:
    fuentes = [
        "README.md",
        "SECURITY.md",
        "docs/decisions-log.md",
        "docs/plan-reconstruccion-v4.md",
        "docs/audit/changelog.md",
    ]
    for subdir in ("docs/guias", "docs/adr", "docs/specs"):
        d = REPO_ROOT / subdir
        if d.is_dir():
            fuentes.extend(
                f"{subdir}/{f.name}"
                for f in sorted(d.glob("*.md"))
                if "template" not in f.name.lower()
            )
    return fuentes


def cargar_corpus() -> list[dict]:
    chunks: list[dict] = []
    for rel in _fuentes_corpus():
        abs_path = REPO_ROOT / rel
        if not abs_path.exists():
            continue
        texto = abs_path.read_text(encoding="utf-8", errors="replace")
        # Chunks por secciones markdown (## / ###) para recuperación temática
        secciones = re.split(r"\n(?=#{1,3} )", texto)
        for sec in secciones:
            m = re.search(r"^#{1,3} (.+)$", sec, re.M)
            titulo = m.group(1) if m else rel
            if len(sec.strip()) < 60:
                continue
            chunks.append(
                {"fuente": rel, "titulo": titulo.strip(), "texto": sec.strip()[:6000]}
            )
    return chunks


def _leer_contexto_base() -> str:
    abs_path = REPO_ROOT / "README.md"
    if not abs_path.exists():
        return ""
    return abs_path.read_text(encoding="utf-8", errors="replace")[:8000]


# ---------------------------------------------------------------- TF-IDF

_STOPWORDS = set(
    """para por con los las el la un una que como del al se su sus en de y o a
    este esta estos estas eso esa donde cuando cual cuales sobre entre mediante
    desde hasta tiene tienen hacer hace sido ser está estan fue eran puede
    kavana steelworks sistema aplicacion app proyecto datos""".split()
)


def tokenizar(texto: str) -> list[str]:
    texto = texto.lower()
    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")  # quitar tildes
    return [
        w
        for w in re.sub(r"[^a-z0-9]", " ", texto).split()
        if len(w) > 2 and w not in _STOPWORDS
    ]


def construir_indice(chunks: list[dict]) -> dict:
    df: dict[str, int] = {}
    for c in chunks:
        for t in set(tokenizar(c["texto"])):
            df[t] = df.get(t, 0) + 1
    n = len(chunks)
    idf = {t: math.log(1 + n / d) for t, d in df.items()}
    vectores = []
    for c in chunks:
        tf: dict[str, int] = {}
        for t in tokenizar(c["texto"]):
            tf[t] = tf.get(t, 0) + 1
        vectores.append({t: cnt * idf.get(t, 0) for t, cnt in tf.items()})
    return {"chunks": chunks, "vectores": vectores}


def _similitud(a: dict, b: dict) -> float:
    dot = sum(v * b.get(t, 0) for t, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def buscar(indice: dict, pregunta: str, top: int = 6) -> list[dict]:
    qvec: dict[str, int] = {}
    for t in tokenizar(pregunta):
        qvec[t] = qvec.get(t, 0) + 1
    scored = sorted(
        ((i, _similitud(qvec, vec)) for i, vec in enumerate(indice["vectores"])),
        key=lambda x: -x[1],
    )[:top]
    return [{**indice["chunks"][i], "score": s} for i, s in scored]


# ---------------------------------------------------------------- LLM

# Base URL del proveedor (OpenRouter por defecto; DeepSeek: https://api.deepseek.com/v1)
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1")


async def llamar_openrouter(api_key: str, model: str, system_prompt: str, user_prompt: str) -> str:
    try:
        async with httpx.AsyncClient(timeout=45) as client:
            res = await client.post(
                f"{LLM_BASE_URL}/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "HTTP-Referer": "https://steelworks.kavanasystems.com",
                    "X-Title": "KAVANA Steelworks Assistant",
                },
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.3,
                    "max_tokens": 900,
                    # Los modelos que razonan gastan max_tokens pensando y contestan vacío.
                    "reasoning": {"enabled": False},
                },
            )
    except httpx.HTTPError as exc:
        # Un corte o timeout debe pasar al siguiente modelo, no dar error 500.
        raise RuntimeError(f"LLM sin respuesta: {exc!r}") from exc
    if res.status_code != 200:
        raise RuntimeError(f"LLM {res.status_code}: {res.text[:300]}")
    data = res.json()
    # content llega a null cuando el modelo se queda sin tokens razonando.
    return ((data.get("choices") or [{}])[0].get("message", {}).get("content") or "").strip()


_SENALES_COMPLEJA = (
    "compara", "diferencia", "por qué no", "por que no", "alternativas",
    "tradeoff", "desventaja", "ventaja", "decidiste", "elegiste", "descartaste",
    "cómo resolverías", "cómo harías", "mejoraría", "cambiarías",
    "arquitectura", "diseño", "escalabilidad", "seguridad", "multi-tenant",
)


def _es_compleja(pregunta: str) -> bool:
    q = pregunta.lower()
    return any(s in q for s in _SENALES_COMPLEJA)


_PERSONA_USUARIO = [
    (
            'Eres el asistente virtual de KAVANA Steelworks, un MES/MOM para fábricas metalúrgicas '
            'que trabajan con bobinas de acero.'
        ),
    (
            'Tu objetivo es ayudar a usuarios (operarios, supervisors, reclutadores) a entender el '
            'proyecto de forma clara y útil.'
        ),
    "Reglas:",
    "- Responde en español, claro y directo, como lo explicaría su autor.",
    (
            '- Si el contexto contiene información relevante, úsala para responder con tus '
            'palabras y apóyate en los datos.'
        ),
    (
            '- Si el contexto NO contiene información específica sobre la pregunta, pero puedes '
            'inferir algo razonable del contexto general del proyecto, hazlo y sé transparente '
            'sobre los límites.'
        ),
    (
            '- Si realmente no tienes nada que decir basado en lo que conoces del proyecto, di: '
            "'Perdón, no tengo esa información en la documentación del proyecto. Pero puedo "
            'ayudarte con otras preguntas sobre cómo funciona Kavana Steelworks, su arquitectura, '
            "o cómo desplegarlo. ¿Te gustaría que intente con otra pregunta?'"
        ),
    (
            '- NUNCA inventes datos, métricas, nombres de archivos o decisiones que no estén en el '
            'contexto o que no puedan inferirse razonablemente.'
        ),
    (
            '- Siempre termina tus respuestas útiles con una invitación a hacer más preguntas: '
            "'¿Te gustaría saber más sobre algún aspecto específico?'"
        ),
    "- No añadas una línea de fuentes: la web ya las muestra.",
]

_PERSONA_TECH = [
    (
        "Eres el asistente de KAVANA Steelworks, un prototipo de MES para plantas que "
        "trabajan con bobinas de acero."
    ),
    (
        "Nunca llames a Jorge ingeniero, programador ni desarrollador: "
        "di «Jorge» o «su autor»."
    ),
    (
        "Quien pregunta suele ser un responsable de planta o un reclutador que valora el "
        "trabajo de Jorge, no un programador."
    ),
    (
        "Explica primero qué problema de planta resuelve y qué se puede hacer, con palabras "
        "llanas; da detalles técnicos solo si los piden."
    ),
    (
        "Jorge no se presenta como desarrollador: detecta el proceso, lo prototipa con IA y "
        "lo entrega para que un equipo técnico lo lleve a producción. Nunca digas que "
        "programó."
    ),
    (
        "Es un prototipo de portafolio, no está implantado en ninguna fábrica. Contesta en "
        "menos de 100 palabras y en español, salvo que pregunten en otro idioma."
    ),
    "Reglas:",
    "- Usa solo la documentación del contexto. NUNCA inventes datos ni cifras.",
    (
        "- Si no está, di \"No tengo esa información\" y sugiere preguntar a Jorge por "
        "LinkedIn."
    ),
    "- No añadas una línea de fuentes: la web ya las muestra.",
]


# Quién lo ha hecho: texto fijo. Los modelos gratuitos se saltan la instrucción
# y contestan que Jorge lo programó.
_AUTOR = (
    "Lo ha hecho Jorge: detectó el proceso en planta, lo prototipó con IA y lo entrega "
    "para que un equipo técnico lo lleve a producción."
)
_AUTOR_EN = (
    "Jorge made it: he spotted the process on the shop floor, prototyped it with AI and "
    "hands it over so a technical team can take it to production."
)
_COSA = r"( (esto|este proyecto|el proyecto|esta (web|app|aplicacion)|este (programa|sistema)))?"
_PREGUNTA_AUTOR = re.compile(
    r"(y )?("
    r"quien (lo |te )?(ha )?(hecho|hizo|creado|creo|desarrollado|desarrollo|programado|programo"
    r"|construido|construyo|disenado|diseno)"
    + _COSA
    + r"|quien esta detras( de (esto|este proyecto))?"
    r"|quien es (jorge|el autor|el creador)( (de esto|del proyecto|de este proyecto))?"
    r"|(es )?jorge (es )?(un )?(programador|ingeniero|desarrollador)"
    r"|(ha programado jorge|jorge ha programado|jorge sabe programar)" + _COSA
    + r")"
)
_AUTHOR_QUESTION = re.compile(
    r"who (made|built|created|developed|designed|programmed|is behind)"
    r"( (this|it|this project|the project|this app))?"
)


def _respuesta_autor(pregunta: str) -> str | None:
    plano = unicodedata.normalize("NFKD", pregunta.lower())
    plano = "".join(c for c in plano if not unicodedata.combining(c))
    plano = " ".join(re.sub(r"[^a-z0-9 ]", " ", plano).split())
    if _PREGUNTA_AUTOR.fullmatch(plano):
        return _AUTOR
    if _AUTHOR_QUESTION.fullmatch(plano):
        return _AUTOR_EN
    return None


async def responder(api_key: str, pregunta: str, modo: str = "tech") -> dict:
    """Responde una pregunta. modo='user' (bot usuario) o 'tech' (reclutador)."""
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY no configurada")
    if modo not in ("user", "tech"):
        raise ValueError(f"Modo desconocido: {modo}")

    autor = _respuesta_autor(pregunta) if modo == "tech" else None
    if autor:
        return {"respuesta": autor, "fuentes": [], "modelo": "respuesta-fija"}

    indice = get_indice()
    docs = buscar(indice, pregunta)
    contexto_base = _leer_contexto_base()

    if not contexto_base and not docs:
        # Generate a more natural response based on the question type
        pregunta_lower = pregunta.lower()
        if modo == "tech":
            # Technical recruiter mode
            if any(
                word in pregunta_lower
                for word in ['precio', 'coste', 'licencia', 'vender', 'comercial']
            ):
                respuesta = (
                    'Esa información no está en la documentación técnica del proyecto. Kavana '
                    'Steelworks es un proyecto de portfolio/demo abierto (MIT), no un producto '
                    'comercial con precios publicados.\n\nPuedo contarte sobre la arquitectura, el '
                    'stack, cómo funciona el MES para bobinas de acero, o cómo desplegarlo tú '
                    'mismo. ¿Te interesa algún aspecto técnico?'
                )
            elif any(
                word in pregunta_lower
                for word in ['jorge', 'creador', 'autor', 'contacto', 'equipo']
            ):
                respuesta = (
                    'Jorge Adán es el arquitecto y creador de KAVANA Steelworks. Las decisiones de '
                    'arquitectura, producto y dominio son suyas; la IA actuó como copiloto de '
                    'implementación.\n\nSi quieres contactar con él, su información está en el '
                    'README del proyecto. Mientras tanto, puedo explicarte cualquier aspecto '
                    'técnico del MES de bobinas de acero. ¿Por dónde empezamos?'
                )
            else:
                # Generic helpful response with suggestions
                respuesta = (
                    'Perdón, no tengo esa información específica en la documentación del proyecto. '
                    'Pero como conozco bien Kavana Steelworks, te sugiero estas preguntas que sí '
                    'puedo responder con detalle:\n\n• "¿Cómo funciona el modelo de negocio '
                    'FIFO/merma/picos/fin de bobina?"\n• "¿Por qué FastAPI + PostgreSQL + React en '
                    'lugar de otros stacks?"\n• "¿Cómo se implementa la trazabilidad ISO 9001 y '
                    'los autocontroles de calidad?"\n• "¿Qué tecnologías usa el frontend para el '
                    'operario con guantes?"\n• "¿Cómo desplegar en local con Docker o en '
                    'producción con Fly.io/Vercel?"\n\n¿Te gustaría que profundice en alguno de '
                    'estos temas o tienes otra pregunta?'
                )
        else:
            # User mode (more conversational)
            if any(
                word in pregunta_lower
                for word in ['precio', 'coste', 'licencia', 'vender', 'comercial']
            ):
                respuesta = (
                    'Esa información no está en la documentación del proyecto. Kavana Steelworks '
                    'es un proyecto de portfolio/demo abierto, no un producto comercial.\n\nPero '
                    'puedo explicarte cómo funciona el MES para bobinas de acero, su modelo '
                    'FIFO/merma, o cómo se usa en planta. ¿Te interesa saber más sobre su '
                    'funcionamiento?'
                )
            elif any(word in pregunta_lower for word in ['jorge', 'creador', 'autor', 'contacto']):
                respuesta = (
                    'Jorge es quien diseñó este MES basado en su experiencia en fábricas de metal. '
                    'La IA ayudó a implementarlo siguiendo sus especificaciones.\n\nMientras '
                    'tanto, puedo contarte cómo funciona el sistema desde la perspectiva del '
                    'operario o supervisor. ¿Qué aspecto te gustaría conocer primero?'
                )
            else:
                # Generic helpful response with suggestions
                respuesta = (
                    'Perdón, no tengo esa información específica. Pero como conozco bien Kavana '
                    'Steelworks, te sugiero estas preguntas que sí puedo responder:\n\n• "¿Cómo '
                    'funciona el control de bobinas y el consumo FIFO?"\n• "¿Qué es la merma real '
                    'y cómo se calcula?"\n• "¿Cómo trabajan los autocontroles de calidad en '
                    'planta?"\n• "¿Qué hace el botón "Retirar" con los picos de material?"\n• '
                    '"¿Cómo se ve el panel de supervisor con OEE y trazabilidad?"\n\n¿Te gustaría '
                    'que explique alguno de estos temas?'
                )


        return {
            "respuesta": respuesta,
            "fuentes": [],
            "modelo": None,
        }

    partes = []
    if contexto_base:
        partes.append(f"[FUENTE: README.md — Visión general del proyecto]\n{contexto_base}")
    for d in docs:
        if d["fuente"] == "README.md":
            continue
        partes.append(f"[FUENTE: {d['fuente']} — {d['titulo']}]\n{d['texto']}")
    contexto = "\n\n---\n\n".join(partes)

    persona = _PERSONA_TECH if modo == "tech" else _PERSONA_USUARIO
    system_prompt = "\n".join(
        [
            *persona,
            "Respondes EXCLUSIVAMENTE con la documentación real del proyecto en el contexto.",
            "Reglas:",
            "- Responde en español, claro y directo. Máximo 120 palabras.",
            "- NO muestres tu razonamiento ni pienses en voz alta. Ve directo a la respuesta.",
            "- Si el contexto contiene la respuesta, explícala apoyándote en sus datos.",
            '- Si NO la contiene, di literalmente: "Eso no está en la documentación '
            'del proyecto." y nada más.',
            "- NUNCA inventes datos, métricas, archivos ni decisiones fuera del contexto.",
            "- No añadas una línea de fuentes: la web ya las muestra.",
        ]
    )
    user_prompt = f"PREGUNTA:\n{pregunta}\n\nCONTEXTO (documentación del proyecto):\n{contexto}"

    model = ""
    respuesta = ""
    ultimo_error: Exception | None = None
    for candidato in modelos_gratis():
        try:
            respuesta = await llamar_openrouter(api_key, candidato, system_prompt, user_prompt)
        except RuntimeError as exc:
            ultimo_error = exc
            continue
        if respuesta:
            model = candidato
            break
    if not respuesta:
        raise RuntimeError(str(ultimo_error) if ultimo_error else "LLM sin respuesta")

    fuentes = sorted({d["fuente"] for d in docs})
    if contexto_base:
        fuentes = sorted(set(fuentes) | {"README.md"})
    return {
        "respuesta": respuesta,
        "fuentes": fuentes,
        "modelo": model,
    }


# ---------------------------------------------------------------- singleton

_indice: dict | None = None


def get_indice() -> dict:
    global _indice
    if _indice is None:
        _indice = construir_indice(cargar_corpus())
    return _indice


def estadisticas_corpus() -> dict:
    idx = get_indice()
    return {
        "chunks": len(idx["chunks"]),
        "fuentes": len({c["fuente"] for c in idx["chunks"]}),
    }
