#!/usr/bin/env python3
"""Carga y modelo de datos de los bancos de preguntas.

Módulo compartido por ``main.py`` (genera PDFs) y ``exam.py`` (examen
simulado). Aquí vive el *parser* de los archivos ``Bancos/**/*.txt``, el
modelo de datos y utilidades de texto y de puntuación.

Sintaxis de los .txt
--------------------
  ``# ...``                 comentario / cabecera (``# Capítulo ...`` = sección)
  ``I.1 ...`` / ``1. ...``  enunciado (admite I.1, III. 3, PBG.1, 15.)
  ``a) ...`` / ``*a) ...``  opción; el ``*`` marca la(s) respuesta(s) correcta(s)
  ``> ...``                 explicación
  ``@ http...``             recurso (enlace / pista)
"""
from __future__ import annotations

import glob
import os
import re
import unicodedata
from dataclasses import dataclass, field

BANCOS_DIR = "Bancos"

# Tipos de banco reconocidos a partir del nombre de archivo.
TECNICA = "tecnica"
REGLAMENTO = "reglamento"

# Orden de presentación preferido de las categorías.
_CATEGORY_ORDER = ["novicio", "general", "superior"]


# --------------------------------------------------------------------------- #
# Modelo de datos
# --------------------------------------------------------------------------- #
@dataclass
class Option:
    letter: str
    text: str
    correct: bool


@dataclass
class Question:
    label: str
    text: str
    chapter: str = ""
    options: list[Option] = field(default_factory=list)
    explanation: str = ""
    url: str = ""

    @property
    def n_correct(self) -> int:
        return sum(1 for o in self.options if o.correct)

    @property
    def is_multi(self) -> bool:
        return self.n_correct > 1


# --------------------------------------------------------------------------- #
# Limpieza / transliteración de texto
# --------------------------------------------------------------------------- #
# U+F057 (zona de uso privado) es un Ω corrupto en los originales. La clave es
# el *codepoint* (entero): str.translate no puede intercalar como str.replace.
_FIX = {0xF057: "Ω"}

# Reemplazos para texto que va dentro de campos de formulario PDF (sólo Latin-1).
_TRANSLIT = {
    "“": '"', "”": '"', "‘": "'", "’": "'",
    "–": "-", "—": "-", "…": "...",
    "Ω": " ohm", "π": "pi", "√": "raiz ", "≈": "~",
    "→": "->", "≤": "<=", "≥": ">=", "×": "x",
}


def clean_text(text: str) -> str:
    """Normaliza a Unicode limpio: restaura Ω y elimina la zona de uso privado."""
    text = text.translate(_FIX)
    return "".join(ch for ch in text if not (0xE000 <= ord(ch) <= 0xF8FF))


def to_latin1(text: str) -> str:
    """Transliterа a Latin-1 (para campos de formulario PDF)."""
    out = []
    for ch in text:
        if ord(ch) <= 0xFF:
            out.append(ch)
        elif ch in _TRANSLIT:
            out.append(_TRANSLIT[ch])
        else:
            norm = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode()
            out.append(norm if norm else "?")
    return "".join(out)


# --------------------------------------------------------------------------- #
# Parser
# --------------------------------------------------------------------------- #
RE_NUM = re.compile(r"^\s*((?:[A-Z]{1,5}\s*\.\s*\d+)|(?:\d+\s*\.))\s*(.*)$")
RE_OPT = re.compile(r"^\s*(\*?)\s*([a-zA-Z])\)\s?(.*)$")
RE_CHAPTER = re.compile(r"^#\s*(Cap[ií]tulo\b.*)$")


def parse_file(path: str) -> list[Question]:
    """Convierte un archivo de banco en una lista de preguntas."""
    questions: list[Question] = []
    chapter = ""
    cur: Question | None = None
    auto = 0

    with open(path, encoding="utf-8") as fh:
        raw_lines = fh.read().splitlines()

    for raw in raw_lines:
        line = raw.rstrip()
        if not line.strip():
            continue

        m_chap = RE_CHAPTER.match(line)
        if m_chap:
            chapter = m_chap.group(1).strip()
            continue
        if line.startswith("#"):
            continue

        if line.startswith(">"):
            if cur is not None:
                cur.explanation = (cur.explanation + " " + line[1:].strip()).strip()
            continue
        if line.startswith("@"):
            if cur is not None:
                cur.url = line[1:].strip()
            continue

        m_opt = RE_OPT.match(line)
        if m_opt and cur is not None:
            star, letter, text = m_opt.groups()
            cur.options.append(Option(letter.lower(), clean_text(text.strip()), bool(star)))
            continue

        m_num = RE_NUM.match(line)
        starts_question = bool(m_num) or (
            line.lstrip().startswith("¿") and cur is not None and bool(cur.options)
        )
        if starts_question:
            cur = _new_question(m_num, line, chapter, auto)
            auto += 1
            questions.append(cur)
            continue

        if cur is not None and not cur.options:
            cur.text = (cur.text + " " + clean_text(line.strip())).strip()

    return [q for q in questions if q.options]


def _new_question(m_num, line: str, chapter: str, auto: int) -> Question:
    if m_num:
        label = re.sub(r"\s+", "", m_num.group(1))
        text = m_num.group(2).strip()
    else:
        label = f"{auto + 1}."
        text = line.strip()
    return Question(label=label, text=clean_text(text), chapter=chapter)


# --------------------------------------------------------------------------- #
# Descubrimiento de categorías
# --------------------------------------------------------------------------- #
def discover_categories(bancos_dir: str = BANCOS_DIR) -> dict[str, dict[str, str]]:
    """Mapea ``categoria -> {tipo_de_banco: ruta}`` a partir de los nombres.

    Ejemplo: ``general-tecnica.txt`` -> ``{"general": {"tecnica": ...}}``.
    """
    cats: dict[str, dict[str, str]] = {}
    pattern = os.path.join(bancos_dir, "**", "*.txt")
    for path in glob.glob(pattern, recursive=True):
        stem = os.path.splitext(os.path.basename(path))[0]
        parts = stem.split("-")
        if len(parts) < 2:
            continue
        category, kind = parts[0].lower(), parts[-1].lower()
        cats.setdefault(category, {})[kind] = path

    ordered = {c: cats[c] for c in _CATEGORY_ORDER if c in cats}
    for c in sorted(cats):  # categorías no previstas, al final
        ordered.setdefault(c, cats[c])
    return ordered


# --------------------------------------------------------------------------- #
# Puntuación
# --------------------------------------------------------------------------- #
def score_selection(options: list[Option], selected: set[int]) -> float:
    """Puntaje en ``[0, 1]`` de una pregunta según las opciones marcadas.

    Crédito parcial para preguntas de opción múltiple::

        (aciertos - errores) / cantidad_de_correctas   (acotado a [0, 1])

    - Opción simple: 1.0 si se marca la correcta y nada más; 0.0 en otro caso.
    - Múltiple: marcar todas las correctas y ninguna incorrecta = 1.0; cada
      incorrecta marcada o cada correcta omitida reduce el puntaje.
    """
    correct = {i for i, o in enumerate(options) if o.correct}
    if not correct:
        return 0.0
    sel = set(selected)
    good = len(sel & correct)
    bad = len(sel - correct)
    return max(0.0, (good - bad) / len(correct))
