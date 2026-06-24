#!/usr/bin/env python3
"""Genera un PDF (clave de respuestas) por cada banco de preguntas.

Para cada archivo ``Bancos/**/*.txt`` produce un PDF en ``output/`` con:

  * Las respuestas correctas YA marcadas: casilla interactiva pre-tildada
    (funciona en lectores con formularios) + resaltado en verde (visible en
    cualquier visor).
  * Un desplegable (combo box) por pregunta para mostrar la explicación
    y el recurso asociado, oculto hasta que se despliega.

Sintaxis de los .txt de entrada
-------------------------------
  ``# ...``                 comentario / cabecera (``# Capítulo ...`` = sección)
  ``I.1 ...`` / ``1. ...``  enunciado de pregunta (admite I.1, III. 3, PBG.1, 15.)
  ``a) ...`` / ``*a) ...``  opción; el ``*`` marca la(s) respuesta(s) correcta(s)
  ``> ...``                 explicación
  ``@ http...``             recurso (enlace)

Uso:
    python main.py                # procesa todo Bancos/ -> output/
    python main.py archivo.txt    # procesa un archivo puntual
"""
from __future__ import annotations

import glob
import os
import re
import sys
import unicodedata
from dataclasses import dataclass, field

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

# --------------------------------------------------------------------------- #
# Configuración
# --------------------------------------------------------------------------- #
BANCOS_DIR = "Bancos"
OUTPUT_DIR = "output"

PAGE_W, PAGE_H = A4
MARGIN = 16 * mm
CONTENT_W = PAGE_W - 2 * MARGIN

# Tipografías (tamaños en puntos)
SIZE_TITLE = 18
SIZE_SUBTITLE = 10.5
SIZE_CHAPTER = 12.5
SIZE_Q = 10.5
SIZE_OPT = 10
SIZE_COMBO = 9
SIZE_FOOTER = 7.5

LEAD_Q = SIZE_Q + 3.5
LEAD_OPT = SIZE_OPT + 3

CB_SIZE = 11           # lado de la casilla de verificación
CB_GAP = 7             # separación casilla -> texto
OPT_LEFT = MARGIN + 6  # sangría izquierda de las opciones
COMBO_H = 16           # alto del desplegable cerrado

# Paleta
C_TEXT = HexColor("#1c1c1c")
C_CORRECT = HexColor("#157a3a")
C_CORRECT_BG = HexColor("#e6f5ec")
C_MUTED = HexColor("#666666")
C_RULE = HexColor("#e2e2e2")
C_ACCENT = HexColor("#0b3d66")
C_COMBO_BORDER = HexColor("#b9c4cc")
C_COMBO_BG = HexColor("#f3f6f8")

# Búsqueda de una tipografía Unicode (necesaria para Ω, π, √, comillas, etc.)
FONT_CANDIDATES = [
    os.environ.get("FONT_PATH", ""),
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/Arial.ttf",
]

FONT = "Body"  # nombre lógico; se sobrescribe si hay fallback a Helvetica
FONT_IS_UNICODE = True


def register_font() -> None:
    """Registra la primera tipografía Unicode disponible.

    Si no se encuentra ninguna, cae a Helvetica (sólo Latin-1) y activa la
    transliteración del cuerpo del documento.
    """
    global FONT, FONT_IS_UNICODE
    for path in FONT_CANDIDATES:
        if path and os.path.isfile(path):
            try:
                pdfmetrics.registerFont(TTFont("Body", path))
                FONT = "Body"
                FONT_IS_UNICODE = True
                return
            except Exception:  # noqa: BLE001 - probamos el siguiente candidato
                continue
    FONT = "Helvetica"
    FONT_IS_UNICODE = False
    sys.stderr.write(
        "[aviso] No se encontró una tipografía Unicode; se usa Helvetica y se "
        "transliteran los símbolos especiales (Ω, π, √...).\n"
        "        Defina FONT_PATH=/ruta/a/fuente.ttf para mejor resultado.\n"
    )


# --------------------------------------------------------------------------- #
# Limpieza / transliteración de texto
# --------------------------------------------------------------------------- #
# U+F057 es un Ω corrupto (uso privado) en los originales -> lo restauramos.
_FIX = {"": "Ω"}

# Reemplazos para texto que va dentro de campos de formulario (sólo Latin-1).
_TRANSLIT = {
    "“": '"', "”": '"', "‘": "'", "’": "'",
    "–": "-", "—": "-", "…": "...",
    "Ω": " ohm", "π": "pi", "√": "raiz ", "≈": "~",
    "→": "->", "≤": "<=", "≥": ">=", "×": "x",
}


def fix_body(text: str) -> str:
    """Normaliza texto para el cuerpo del PDF (admite Unicode)."""
    for bad, good in _FIX.items():
        text = text.replace(bad, good)
    # Elimina restos de la zona de uso privado que ninguna fuente representa.
    text = "".join(ch for ch in text if not (0xE000 <= ord(ch) <= 0xF8FF))
    if not FONT_IS_UNICODE:
        text = to_latin1(text)
    return text


def to_latin1(text: str) -> str:
    """Transliterа a Latin-1 para los campos de formulario (combo/casillas)."""
    out = []
    for ch in text:
        if ord(ch) <= 0xFF:
            out.append(ch)
            continue
        if ch in _TRANSLIT:
            out.append(_TRANSLIT[ch])
            continue
        norm = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode()
        out.append(norm if norm else "?")
    return "".join(out)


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
    auto = 0  # numeración para preguntas sin etiqueta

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
                extra = line[1:].strip()
                cur.explanation = (cur.explanation + " " + extra).strip()
            continue
        if line.startswith("@"):
            if cur is not None:
                cur.url = line[1:].strip()
            continue

        # Opción de la pregunta en curso.
        m_opt = RE_OPT.match(line)
        if m_opt and cur is not None:
            star, letter, text = m_opt.groups()
            cur.options.append(Option(letter.lower(), fix_body(text.strip()), bool(star)))
            continue

        # Nueva pregunta: etiqueta numérica/romana o un enunciado sin número
        # (empieza con "¿" cuando ya cerramos la pregunta anterior).
        m_num = RE_NUM.match(line)
        starts_question = bool(m_num) or (
            line.lstrip().startswith("¿") and cur is not None and bool(cur.options)
        )
        if starts_question:
            cur = _new_question(m_num, line, chapter, auto)
            auto += 1
            questions.append(cur)
            continue

        # Continuación del enunciado (enunciado partido en varias líneas).
        if cur is not None and not cur.options:
            cur.text = (cur.text + " " + fix_body(line.strip())).strip()

    return [q for q in questions if q.options]


def _new_question(m_num, line: str, chapter: str, auto: int) -> Question:
    if m_num:
        label = re.sub(r"\s+", "", m_num.group(1))
        text = m_num.group(2).strip()
    else:
        label = f"{auto + 1}."
        text = line.strip()
    return Question(label=label, text=fix_body(text), chapter=chapter)


# --------------------------------------------------------------------------- #
# Utilidades de dibujo
# --------------------------------------------------------------------------- #
def wrap(text: str, font: str, size: float, max_w: float) -> list[str]:
    """Ajuste de línea voraz por ancho real de glifos."""
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    cur = words[0]
    for word in words[1:]:
        trial = f"{cur} {word}"
        if pdfmetrics.stringWidth(trial, font, size) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = word  # palabra más ancha que la caja: se recortará
    lines.append(cur)
    return lines


class PdfBuilder:
    """Encapsula el canvas, la paginación y los widgets de formulario."""

    def __init__(self, out_path: str, title: str, subtitle: str):
        self.c = canvas.Canvas(out_path, pagesize=A4)
        self.c.setTitle(title)
        self.af = self.c.acroForm
        self.title = title
        self.subtitle = subtitle
        self.page = 0
        self.y = 0.0
        self._field_id = 0
        self._start_page(first=True)

    # -- paginación ------------------------------------------------------- #
    def _start_page(self, first: bool = False) -> None:
        if not first:
            self._footer()
            self.c.showPage()
        self.page += 1
        self.y = PAGE_H - MARGIN
        if first:
            self._cover_header()
        else:
            self.y -= 4

    def _cover_header(self) -> None:
        c = self.c
        c.setFillColor(C_ACCENT)
        c.rect(0, PAGE_H - 30 * mm, PAGE_W, 30 * mm, fill=1, stroke=0)
        c.setFillColor(white)
        c.setFont(FONT, SIZE_TITLE)
        c.drawString(MARGIN, PAGE_H - 16 * mm, self.title)
        c.setFont(FONT, SIZE_SUBTITLE)
        c.drawString(MARGIN, PAGE_H - 23 * mm, self.subtitle)
        self.y = PAGE_H - 30 * mm - 8
        c.setFillColor(C_MUTED)
        note = ("Clave de respuestas — las correctas están tildadas y resaltadas. "
                "Use un visor con formularios (p. ej. Adobe Acrobat Reader) para "
                "abrir los desplegables de explicación.")
        for ln in wrap(note, FONT, SIZE_FOOTER + 0.5, CONTENT_W):
            self.y -= 10
            c.setFont(FONT, SIZE_FOOTER + 0.5)
            c.drawString(MARGIN, self.y, ln)
        self.y -= 8

    def _footer(self) -> None:
        c = self.c
        c.setStrokeColor(C_RULE)
        c.setLineWidth(0.5)
        c.line(MARGIN, MARGIN - 4, PAGE_W - MARGIN, MARGIN - 4)
        c.setFillColor(C_MUTED)
        c.setFont(FONT, SIZE_FOOTER)
        c.drawString(MARGIN, MARGIN - 13, "Banco CC-BY LU1BA · Clave de respuestas")
        c.drawRightString(PAGE_W - MARGIN, MARGIN - 13, f"Página {self.page}")

    def ensure(self, needed: float) -> None:
        if self.y - needed < MARGIN + 14:
            self._start_page()

    def _next_field(self) -> int:
        self._field_id += 1
        return self._field_id

    # -- texto ------------------------------------------------------------ #
    def text_line(self, x: float, baseline: float, txt: str, size: float,
                  color=C_TEXT, bold: bool = False) -> None:
        c = self.c
        c.setFillColor(color)
        c.setFont(FONT, size)
        c.drawString(x, baseline, txt)
        if bold:  # negrita simulada (una sola tipografía Unicode)
            c.drawString(x + 0.35, baseline, txt)

    # -- bloques ---------------------------------------------------------- #
    def chapter_header(self, name: str) -> None:
        self.ensure(34)
        self.y -= 10
        c = self.c
        c.setFillColor(C_ACCENT)
        c.rect(MARGIN, self.y - 4, 3, SIZE_CHAPTER + 4, fill=1, stroke=0)
        for ln in wrap(name, FONT, SIZE_CHAPTER, CONTENT_W - 12):
            base = self.y - SIZE_CHAPTER + 1
            self.text_line(MARGIN + 10, base, ln, SIZE_CHAPTER, C_ACCENT, bold=True)
            self.y -= LEAD_Q
        self.y -= 4

    def question(self, q: Question) -> None:
        height = self._measure(q)
        self.ensure(min(height, PAGE_H - 2 * MARGIN - 20))

        # Enunciado
        head = f"{q.label}  {q.text}"
        for ln in wrap(head, FONT, SIZE_Q, CONTENT_W):
            self.y -= LEAD_Q
            self.text_line(MARGIN, self.y, ln, SIZE_Q, C_TEXT, bold=True)
        self.y -= 3

        # Opciones
        text_x = OPT_LEFT + CB_SIZE + CB_GAP
        text_w = PAGE_W - MARGIN - text_x
        for opt in q.options:
            label = f"{opt.letter}) {opt.text}"
            lines = wrap(label, FONT, SIZE_OPT, text_w)
            row_h = max(CB_SIZE + 4, len(lines) * LEAD_OPT)
            self.ensure(row_h)
            first_base = self.y - SIZE_OPT - 1

            if opt.correct:  # banda de resaltado
                band_bottom = first_base - (row_h - SIZE_OPT - 1) - 2
                self.c.setFillColor(C_CORRECT_BG)
                self.c.rect(MARGIN, band_bottom, CONTENT_W, row_h + 2,
                            fill=1, stroke=0)

            self._checkbox(opt.correct, OPT_LEFT, first_base - 1)

            color = C_CORRECT if opt.correct else C_TEXT
            base = first_base
            for ln in lines:
                self.text_line(text_x, base, ln, SIZE_OPT, color, bold=opt.correct)
                base -= LEAD_OPT
            self.y -= row_h

        # Desplegable de explicación
        if q.explanation or q.url:
            self.y -= 6
            self.ensure(COMBO_H + 4)
            self._explanation_combo(q)
            self.y -= COMBO_H

        # Separador entre preguntas
        self.y -= 9
        self.c.setStrokeColor(C_RULE)
        self.c.setLineWidth(0.5)
        self.c.line(MARGIN, self.y, PAGE_W - MARGIN, self.y)
        self.y -= 3

    def _measure(self, q: Question) -> float:
        """Alto aproximado del bloque (para decidir el salto de página)."""
        h = 0.0
        head = f"{q.label}  {q.text}"
        h += len(wrap(head, FONT, SIZE_Q, CONTENT_W)) * LEAD_Q + 3
        text_x = OPT_LEFT + CB_SIZE + CB_GAP
        text_w = PAGE_W - MARGIN - text_x
        for opt in q.options:
            label = f"{opt.letter}) {opt.text}"
            lines = wrap(label, FONT, SIZE_OPT, text_w)
            h += max(CB_SIZE + 4, len(lines) * LEAD_OPT)
        if q.explanation or q.url:
            h += COMBO_H + 6
        return h + 12

    # -- widgets ---------------------------------------------------------- #
    def _checkbox(self, checked: bool, x: float, y: float) -> None:
        border = C_CORRECT if checked else C_COMBO_BORDER
        fill = C_CORRECT_BG if checked else white
        self.af.checkbox(
            name=f"q{self._next_field()}",
            checked=checked,
            x=x, y=y, size=CB_SIZE,
            buttonStyle="check",
            borderColor=border, fillColor=fill, textColor=C_CORRECT,
            borderWidth=1, fieldFlags="readOnly", annotationFlags="print",
        )

    def _explanation_combo(self, q: Question) -> None:
        header = "Ver explicación  [+]"
        body = to_latin1(q.explanation.strip())
        opt_w = CONTENT_W - 12
        options = [header]
        if body:
            options += wrap(body, FONT, SIZE_COMBO, opt_w)
        if q.url:
            options += wrap("Recurso: " + to_latin1(q.url), FONT, SIZE_COMBO, opt_w)

        top = self.y
        self.af.choice(
            name=f"expl{self._next_field()}",
            value=header,
            options=options,
            x=MARGIN, y=top - COMBO_H, width=CONTENT_W, height=COMBO_H,
            fontName=None, fontSize=SIZE_COMBO,
            fieldFlags="combo",
            borderColor=C_COMBO_BORDER, fillColor=C_COMBO_BG, textColor=C_ACCENT,
            borderWidth=1, annotationFlags="print",
        )

    def save(self) -> None:
        self._footer()
        self.c.save()


# --------------------------------------------------------------------------- #
# Títulos a partir del nombre de archivo
# --------------------------------------------------------------------------- #
_CATEGORY = {"general": "General", "novicio": "Novicio", "superior": "Superior"}
_KIND = {
    "reglamento": "Reglamentación y Ética",
    "tecnica": "Técnica y Electrónica",
}


def titles_for(path: str) -> tuple[str, str]:
    stem = os.path.splitext(os.path.basename(path))[0]
    parts = stem.split("-")
    cat = _CATEGORY.get(parts[0].lower(), parts[0].title()) if parts else stem
    kind = _KIND.get(parts[-1].lower(), parts[-1].title()) if len(parts) > 1 else ""
    title = f"{cat} · {kind}".strip(" ·")
    return title, "Banco de Preguntas y Respuestas para Examen de Radioaficionado"


# --------------------------------------------------------------------------- #
# Generación
# --------------------------------------------------------------------------- #
def build_pdf(src: str, out_dir: str) -> tuple[str, int]:
    questions = parse_file(src)
    if not questions:
        raise ValueError(f"No se encontraron preguntas en {src}")

    title, subtitle = titles_for(src)
    out_path = os.path.join(out_dir, os.path.splitext(os.path.basename(src))[0] + ".pdf")
    builder = PdfBuilder(out_path, title, subtitle)

    prev_chapter = None
    for q in questions:
        if q.chapter and q.chapter != prev_chapter:
            builder.chapter_header(q.chapter)
            prev_chapter = q.chapter
        builder.question(q)
    builder.save()
    return out_path, len(questions)


def collect_sources(args: list[str]) -> list[str]:
    if args:
        return args
    pattern = os.path.join(BANCOS_DIR, "**", "*.txt")
    return sorted(glob.glob(pattern, recursive=True))


def main(argv: list[str]) -> int:
    register_font()
    sources = collect_sources(argv)
    if not sources:
        sys.stderr.write(f"No se hallaron .txt en {BANCOS_DIR}/\n")
        return 1

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    total = 0
    for src in sources:
        try:
            out_path, n = build_pdf(src, OUTPUT_DIR)
        except Exception as exc:  # noqa: BLE001 - reportar y seguir
            sys.stderr.write(f"[error] {src}: {exc}\n")
            continue
        total += n
        print(f"✓ {out_path}  ({n} preguntas)")
    print(f"\nListo: {total} preguntas en {len(sources)} banco(s) -> {OUTPUT_DIR}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
