#!/usr/bin/env python3
"""Genera un PDF (clave de respuestas) por cada banco de preguntas.

Para cada archivo ``Bancos/**/*.txt`` produce un PDF en ``output/`` con:

  * Las respuestas correctas YA marcadas: casilla interactiva pre-tildada
    (funciona en lectores con formularios) + resaltado en verde (visible en
    cualquier visor).
  * Un desplegable (combo box) por pregunta para mostrar la explicación
    y el recurso asociado, oculto hasta que se despliega.

El parser y el modelo de datos viven en ``bank.py``.

Uso:
    python main.py                # procesa todo Bancos/ -> output/
    python main.py archivo.txt    # procesa un archivo puntual
"""
from __future__ import annotations

import glob
import os
import sys

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from bank import BANCOS_DIR, Option, Question, parse_file, to_latin1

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

FONT = "Body"
FONT_IS_UNICODE = True


def register_font() -> None:
    """Registra la primera tipografía Unicode disponible (o Helvetica)."""
    global FONT, FONT_IS_UNICODE
    for path in FONT_CANDIDATES:
        if path and os.path.isfile(path):
            try:
                pdfmetrics.registerFont(TTFont("Body", path))
                FONT, FONT_IS_UNICODE = "Body", True
                return
            except Exception:  # noqa: BLE001 - probamos el siguiente candidato
                continue
    FONT, FONT_IS_UNICODE = "Helvetica", False
    sys.stderr.write(
        "[aviso] No se encontró una tipografía Unicode; se usa Helvetica y se "
        "transliteran los símbolos especiales (Ω, π, √...).\n"
        "        Defina FONT_PATH=/ruta/a/fuente.ttf para mejor resultado.\n"
    )


def _for_body(q: Question) -> Question:
    """Transliterа el texto a Latin-1 sólo si no hay tipografía Unicode."""
    if FONT_IS_UNICODE:
        return q
    return Question(
        label=to_latin1(q.label),
        text=to_latin1(q.text),
        chapter=to_latin1(q.chapter),
        options=[Option(o.letter, to_latin1(o.text), o.correct) for o in q.options],
        explanation=q.explanation,
        url=q.url,
    )


# --------------------------------------------------------------------------- #
# Dibujo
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
            cur = word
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

    def text_line(self, x: float, baseline: float, txt: str, size: float,
                  color=C_TEXT, bold: bool = False) -> None:
        c = self.c
        c.setFillColor(color)
        c.setFont(FONT, size)
        c.drawString(x, baseline, txt)
        if bold:  # negrita simulada (una sola tipografía Unicode)
            c.drawString(x + 0.35, baseline, txt)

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

        head = f"{q.label}  {q.text}"
        for ln in wrap(head, FONT, SIZE_Q, CONTENT_W):
            self.y -= LEAD_Q
            self.text_line(MARGIN, self.y, ln, SIZE_Q, C_TEXT, bold=True)
        self.y -= 3

        text_x = OPT_LEFT + CB_SIZE + CB_GAP
        text_w = PAGE_W - MARGIN - text_x
        for opt in q.options:
            label = f"{opt.letter}) {opt.text}"
            lines = wrap(label, FONT, SIZE_OPT, text_w)
            row_h = max(CB_SIZE + 4, len(lines) * LEAD_OPT)
            self.ensure(row_h)
            first_base = self.y - SIZE_OPT - 1

            if opt.correct:
                band_bottom = first_base - (row_h - SIZE_OPT - 1) - 2
                self.c.setFillColor(C_CORRECT_BG)
                self.c.rect(MARGIN, band_bottom, CONTENT_W, row_h + 2, fill=1, stroke=0)

            self._checkbox(opt.correct, OPT_LEFT, first_base - 1)

            color = C_CORRECT if opt.correct else C_TEXT
            base = first_base
            for ln in lines:
                self.text_line(text_x, base, ln, SIZE_OPT, color, bold=opt.correct)
                base -= LEAD_OPT
            self.y -= row_h

        if q.explanation or q.url:
            self.y -= 6
            self.ensure(COMBO_H + 4)
            self._explanation_combo(q)
            self.y -= COMBO_H

        self.y -= 9
        self.c.setStrokeColor(C_RULE)
        self.c.setLineWidth(0.5)
        self.c.line(MARGIN, self.y, PAGE_W - MARGIN, self.y)
        self.y -= 3

    def _measure(self, q: Question) -> float:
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
_KIND = {"reglamento": "Reglamentación y Ética", "tecnica": "Técnica y Electrónica"}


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
    questions = [_for_body(q) for q in parse_file(src)]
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
    return sorted(glob.glob(os.path.join(BANCOS_DIR, "**", "*.txt"), recursive=True))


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
