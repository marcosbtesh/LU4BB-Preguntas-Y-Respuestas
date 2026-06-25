#!/usr/bin/env python3
"""Examen simulado (mock exam) de radioaficionado — app web local.

Sólo usa la biblioteca estándar de Python: no requiere instalar nada.

    python exam.py

Abre el navegador en un examen de 30 preguntas (15 de Técnica + 15 de
Reglamentación elegidas al azar). Se elige la categoría (Novicio / General /
Superior). Durante el examen NO se muestran pistas ni las respuestas
correctas. Al enviar (Submit) se calcula el resultado:

  * Se aprueba con 70% sobre el total de 30 preguntas.
  * Las preguntas de opción múltiple otorgan crédito parcial:
    (aciertos - errores) / cantidad_de_correctas, acotado a [0, 1].
  * Se muestra qué preguntas fueron correctas / parciales / incorrectas,
    junto con la explicación y la pista/recurso (si existen), sin desplegables.
"""
from __future__ import annotations

import html
import random
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from bank import (
    BANCOS_DIR,
    REGLAMENTO,
    TECNICA,
    Option,
    Question,
    discover_categories,
    parse_file,
    score_selection,
)

# --------------------------------------------------------------------------- #
# Configuración del examen
# --------------------------------------------------------------------------- #
N_PER_BANK = 15          # preguntas por banco (Técnica y Reglamentación)
PASS_PCT = 70.0          # porcentaje mínimo para aprobar
HOST = "127.0.0.1"
PORT = 8000
MAX_EXAMS = 64           # límite de exámenes en memoria

CATEGORY_LABELS = {"novicio": "Novicio", "general": "General", "superior": "Superior"}
BANK_LABELS = {TECNICA: "Técnica y Electrónica", REGLAMENTO: "Reglamentación y Ética"}

CATEGORIES = discover_categories(BANCOS_DIR)

# token -> {"category", "items": [{"bank", "q": Question, "opts": [Option]}]}
EXAMS: dict[str, dict] = {}
_LOCK = threading.Lock()


# --------------------------------------------------------------------------- #
# Construcción y corrección del examen
# --------------------------------------------------------------------------- #
def build_exam(category: str) -> str:
    """Crea un examen para la categoría y devuelve su token."""
    pair = CATEGORIES[category]
    items: list[dict] = []
    for bank_kind in (TECNICA, REGLAMENTO):
        path = pair.get(bank_kind)
        if not path:
            continue
        questions = parse_file(path)
        chosen = random.sample(questions, min(N_PER_BANK, len(questions)))
        for q in chosen:
            opts = q.options[:]
            random.shuffle(opts)  # baraja las opciones (sin pistas de posición)
            items.append({"bank": bank_kind, "q": q, "opts": opts})

    token = secrets.token_urlsafe(9)
    with _LOCK:
        if len(EXAMS) >= MAX_EXAMS:
            EXAMS.pop(next(iter(EXAMS)))
        EXAMS[token] = {"category": category, "items": items}
    return token


def grade(exam: dict, answers: dict[str, list[str]]) -> dict:
    """Corrige el examen. ``answers`` mapea ``q{idx}`` -> lista de índices."""
    results = []
    totals = {TECNICA: 0.0, REGLAMENTO: 0.0}
    counts = {TECNICA: 0, REGLAMENTO: 0}
    for idx, item in enumerate(exam["items"]):
        opts: list[Option] = item["opts"]
        raw = answers.get(f"q{idx}", [])
        selected = {int(v) for v in raw if v.isdigit() and int(v) < len(opts)}
        points = score_selection(opts, selected)
        totals[item["bank"]] += points
        counts[item["bank"]] += 1
        results.append({"item": item, "selected": selected, "points": points})

    n = len(exam["items"])
    total_points = sum(totals.values())
    pct = (total_points / n * 100.0) if n else 0.0
    return {
        "results": results,
        "n": n,
        "total_points": total_points,
        "pct": pct,
        "passed": pct >= PASS_PCT,
        "totals": totals,
        "counts": counts,
    }


# --------------------------------------------------------------------------- #
# Plantillas HTML
# --------------------------------------------------------------------------- #
CSS = """
:root{
  --bg:#eef1f5; --surface:#ffffff; --ink:#16202b; --muted:#5d6b7a;
  --accent:#0b3d66; --accent-2:#1763a6; --line:#dfe5ec;
  --ok:#157a3a; --ok-bg:#e7f6ec; --bad:#b3261e; --bad-bg:#fdeceb;
  --warn:#8a6d00; --warn-bg:#fbf3d6;
  --radius:14px; --shadow:0 1px 2px rgba(16,32,43,.06),0 8px 24px rgba(16,32,43,.06);
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
  font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
  line-height:1.5;-webkit-font-smoothing:antialiased}
.wrap{max-width:820px;margin:0 auto;padding:28px 20px 140px}
header.top{background:linear-gradient(120deg,var(--accent),var(--accent-2));color:#fff;
  padding:30px 20px;box-shadow:var(--shadow)}
header.top .inner{max-width:820px;margin:0 auto}
header.top h1{margin:0;font-size:26px;letter-spacing:.2px}
header.top p{margin:6px 0 0;opacity:.9;font-size:14px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);
  box-shadow:var(--shadow);padding:20px 22px;margin:18px 0}
.qnum{font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--accent-2)}
.qtext{font-size:16px;font-weight:600;margin:6px 0 14px}
.sec{display:flex;align-items:baseline;gap:10px;margin:34px 2px 6px}
.sec h2{font-size:15px;margin:0;text-transform:uppercase;letter-spacing:.08em;color:var(--accent)}
.sec .rule{flex:1;height:1px;background:var(--line)}
ul.opts{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:8px}
label.opt{display:flex;gap:12px;align-items:flex-start;padding:11px 13px;border:1px solid var(--line);
  border-radius:10px;cursor:pointer;transition:border-color .12s,background .12s}
label.opt:hover{border-color:var(--accent-2);background:#f6f9fc}
label.opt input{margin-top:3px;width:17px;height:17px;accent-color:var(--accent-2);flex:none}
label.opt .ltr{font-weight:700;color:var(--muted);flex:none}
.hint{background:#fff;border:1px dashed var(--line);border-radius:10px;padding:12px 14px;
  color:var(--muted);font-size:14px;margin:18px 0}
.btn{appearance:none;border:0;border-radius:11px;background:var(--accent);color:#fff;
  font-size:16px;font-weight:600;padding:13px 22px;cursor:pointer;transition:filter .12s}
.btn:hover{filter:brightness(1.08)}
.btn.secondary{background:#fff;color:var(--accent);border:1px solid var(--line)}
.choices{display:flex;flex-direction:column;gap:10px;margin:18px 0}
.choices label{display:flex;gap:12px;align-items:center;padding:15px 16px;border:1px solid var(--line);
  border-radius:12px;cursor:pointer;background:#fff;transition:border-color .12s,box-shadow .12s}
.choices label:hover{border-color:var(--accent-2);box-shadow:var(--shadow)}
.choices input{width:18px;height:18px;accent-color:var(--accent-2)}
.choices .name{font-weight:600}
.choices .desc{color:var(--muted);font-size:13px}
.bar{position:fixed;left:0;right:0;bottom:0;background:rgba(255,255,255,.92);
  backdrop-filter:saturate(1.4) blur(8px);border-top:1px solid var(--line);
  padding:14px 20px;display:flex;align-items:center;gap:16px;justify-content:center}
.bar .inner{max-width:820px;width:100%;margin:0 auto;display:flex;align-items:center;gap:16px}
.bar .count{color:var(--muted);font-size:14px}
.bar .grow{flex:1}
/* resultados */
.banner{border-radius:var(--radius);padding:22px 24px;margin:18px 0;box-shadow:var(--shadow)}
.banner.pass{background:var(--ok-bg);border:1px solid #bfe6cd}
.banner.fail{background:var(--bad-bg);border:1px solid #f3c9c6}
.banner h2{margin:0;font-size:24px}
.banner.pass h2{color:var(--ok)} .banner.fail h2{color:var(--bad)}
.banner .score{font-size:34px;font-weight:800;margin:6px 0 0}
.banner .sub{color:var(--muted);margin-top:6px;font-size:14px}
.pill{display:inline-block;font-size:12px;font-weight:700;border-radius:999px;padding:3px 10px}
.pill.ok{background:var(--ok-bg);color:var(--ok)}
.pill.bad{background:var(--bad-bg);color:var(--bad)}
.pill.partial{background:var(--warn-bg);color:var(--warn)}
.res-card{border-left:5px solid var(--line)}
.res-card.ok{border-left-color:var(--ok)}
.res-card.bad{border-left-color:var(--bad)}
.res-card.partial{border-left-color:var(--warn)}
ul.review{list-style:none;margin:12px 0 0;padding:0;display:flex;flex-direction:column;gap:7px}
ul.review li{padding:10px 13px;border-radius:9px;border:1px solid var(--line);display:flex;gap:10px;align-items:flex-start}
li.is-correct{background:var(--ok-bg);border-color:#bfe6cd}
li.is-missed{background:#fff;border-color:#bfe6cd;border-style:dashed}
li.is-wrong{background:var(--bad-bg);border-color:#f3c9c6}
li .tag{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.04em;flex:none;margin-top:2px;min-width:96px}
li.is-correct .tag{color:var(--ok)} li.is-missed .tag{color:var(--ok)} li.is-wrong .tag{color:var(--bad)}
.explain{margin-top:14px;background:#f6f9fc;border:1px solid var(--line);border-radius:10px;padding:13px 15px;font-size:14px}
.explain .lbl{font-weight:700;color:var(--accent)}
.explain a{color:var(--accent-2)}
.meta{color:var(--muted);font-size:13px;margin-top:8px}
"""


def page(title: str, body: str) -> bytes:
    doc = f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title><style>{CSS}</style></head>
<body>{body}</body></html>"""
    return doc.encode("utf-8")


def home_page() -> bytes:
    if not CATEGORIES:
        body = ('<div class="wrap"><div class="card"><h1>Sin bancos</h1>'
                f'<p>No se encontraron archivos en <code>{BANCOS_DIR}/</code>.</p>'
                '</div></div>')
        return page("Examen simulado", body)

    choices = []
    for i, cat in enumerate(CATEGORIES):
        label = CATEGORY_LABELS.get(cat, cat.title())
        pair = CATEGORIES[cat]
        kinds = ", ".join(BANK_LABELS.get(k, k) for k in (TECNICA, REGLAMENTO) if k in pair)
        checked = "checked" if i == 0 else ""
        choices.append(
            f'<label><input type="radio" name="category" value="{html.escape(cat)}" {checked}>'
            f'<span><span class="name">{html.escape(label)}</span><br>'
            f'<span class="desc">{html.escape(kinds)}</span></span></label>'
        )

    body = f"""
<header class="top"><div class="inner">
  <h1>Examen simulado de Radioaficionado</h1>
  <p>15 preguntas de Técnica + 15 de Reglamentación · se aprueba con {int(PASS_PCT)}%</p>
</div></header>
<div class="wrap">
  <div class="card">
    <p class="qnum">Paso 1 de 2</p>
    <h2 class="qtext">Elegí la categoría del examen</h2>
    <form method="post" action="/start">
      <div class="choices">{''.join(choices)}</div>
      <button class="btn" type="submit">Comenzar examen →</button>
    </form>
  </div>
  <div class="hint">
    <strong>Cómo funciona:</strong> 30 preguntas elegidas al azar. Durante el
    examen no se muestran pistas ni las respuestas correctas. Algunas preguntas
    pueden tener <strong>más de una respuesta correcta</strong>. Al finalizar
    verás tu puntaje, si aprobaste, y la corrección detallada con explicaciones.
  </div>
</div>"""
    return page("Examen simulado", body)


def _options_html(qi: int, opts: list[Option]) -> str:
    rows = []
    for oi, opt in enumerate(opts):
        ltr = chr(65 + oi)
        rows.append(
            f'<li><label class="opt">'
            f'<input type="checkbox" name="q{qi}" value="{oi}">'
            f'<span class="ltr">{ltr}</span>'
            f'<span>{html.escape(opt.text)}</span></label></li>'
        )
    return f'<ul class="opts">{"".join(rows)}</ul>'


def exam_page(token: str, exam: dict) -> bytes:
    cat_label = CATEGORY_LABELS.get(exam["category"], exam["category"].title())
    blocks = []
    prev_bank = None
    for qi, item in enumerate(exam["items"]):
        if item["bank"] != prev_bank:
            prev_bank = item["bank"]
            blocks.append(
                f'<div class="sec"><h2>{html.escape(BANK_LABELS.get(item["bank"], item["bank"]))}</h2>'
                f'<span class="rule"></span></div>'
            )
        q: Question = item["q"]
        blocks.append(
            f'<div class="card" data-q="{qi}">'
            f'<p class="qnum">Pregunta {qi + 1} de {len(exam["items"])}</p>'
            f'<p class="qtext">{html.escape(q.text)}</p>'
            f'{_options_html(qi, item["opts"])}</div>'
        )

    body = f"""
<header class="top"><div class="inner">
  <h1>Examen · {html.escape(cat_label)}</h1>
  <p>Respondé las 30 preguntas y presioná Enviar. No hay pistas durante el examen.</p>
</div></header>
<form method="post" action="/submit/{html.escape(token)}" id="examForm">
  <div class="wrap">{''.join(blocks)}</div>
  <div class="bar"><div class="inner">
    <span class="count"><b id="answered">0</b> / {len(exam["items"])} respondidas</span>
    <span class="grow"></span>
    <button class="btn" type="submit">Enviar y corregir</button>
  </div></div>
</form>
<script>
  const form = document.getElementById('examForm');
  const total = {len(exam["items"])};
  function answered() {{
    let n = 0;
    document.querySelectorAll('.card[data-q]').forEach(card => {{
      if (card.querySelector('input[type=checkbox]:checked')) n++;
    }});
    document.getElementById('answered').textContent = n;
    return n;
  }}
  form.addEventListener('change', answered);
  form.addEventListener('submit', e => {{
    if (answered() < total &&
        !confirm('Quedan preguntas sin responder. ¿Enviar de todas formas?')) {{
      e.preventDefault();
    }}
  }});
  answered();
</script>"""
    return page("Examen en curso", body)


def _review_html(item: dict, selected: set[int]) -> str:
    rows = []
    for oi, opt in enumerate(item["opts"]):
        ltr = chr(65 + oi)
        chosen = oi in selected
        if opt.correct and chosen:
            cls, tag = "is-correct", "Tu respuesta ✓"
        elif opt.correct and not chosen:
            cls, tag = "is-missed", "Correcta (no marcada)"
        elif chosen and not opt.correct:
            cls, tag = "is-wrong", "Tu respuesta ✗"
        else:
            cls, tag = "", ""
        tag_html = f'<span class="tag">{tag}</span>' if tag else '<span class="tag"></span>'
        rows.append(
            f'<li class="{cls}">{tag_html}'
            f'<span><b>{ltr})</b> {html.escape(opt.text)}</span></li>'
        )
    return f'<ul class="review">{"".join(rows)}</ul>'


def _explain_html(q: Question) -> str:
    parts = []
    if q.explanation:
        parts.append(f'<span class="lbl">Explicación:</span> {html.escape(q.explanation)}')
    if q.url:
        url = html.escape(q.url)
        parts.append(f'<span class="lbl">Pista / recurso:</span> '
                     f'<a href="{url}" target="_blank" rel="noopener">{url}</a>')
    if not parts:
        return ""
    return f'<div class="explain">{"<br>".join(parts)}</div>'


def results_page(exam: dict, report: dict) -> bytes:
    cat_label = CATEGORY_LABELS.get(exam["category"], exam["category"].title())
    passed = report["passed"]
    banner_cls = "pass" if passed else "fail"
    verdict = "¡Aprobado!" if passed else "No aprobado"

    def fmt(x: float) -> str:
        return f"{x:.1f}".rstrip("0").rstrip(".")

    sub = []
    for bank in (TECNICA, REGLAMENTO):
        if report["counts"].get(bank):
            sub.append(f'{BANK_LABELS.get(bank, bank)}: '
                       f'{fmt(report["totals"][bank])} / {report["counts"][bank]}')
    sub_line = " · ".join(sub)

    cards = []
    prev_bank = None
    for qi, res in enumerate(report["results"]):
        item = res["item"]
        if item["bank"] != prev_bank:
            prev_bank = item["bank"]
            cards.append(
                f'<div class="sec"><h2>{html.escape(BANK_LABELS.get(item["bank"], item["bank"]))}</h2>'
                f'<span class="rule"></span></div>'
            )
        q: Question = item["q"]
        pts = res["points"]
        if pts >= 0.999:
            kind, pill = "ok", '<span class="pill ok">Correcta</span>'
        elif pts > 0:
            kind, pill = "partial", f'<span class="pill partial">Parcial · {fmt(pts)}/1</span>'
        else:
            kind, pill = "bad", '<span class="pill bad">Incorrecta</span>'
        cards.append(
            f'<div class="card res-card {kind}">'
            f'<p class="qnum">Pregunta {qi + 1} {pill}</p>'
            f'<p class="qtext">{html.escape(q.text)}</p>'
            f'{_review_html(item, res["selected"])}'
            f'{_explain_html(q)}</div>'
        )

    body = f"""
<header class="top"><div class="inner">
  <h1>Resultado · {html.escape(cat_label)}</h1>
  <p>Corrección detallada del examen simulado</p>
</div></header>
<div class="wrap">
  <div class="banner {banner_cls}">
    <h2>{verdict}</h2>
    <div class="score">{fmt(report["total_points"])} / {report["n"]} &middot; {report["pct"]:.1f}%</div>
    <div class="sub">Necesitás {int(PASS_PCT)}% para aprobar. {html.escape(sub_line)}</div>
  </div>
  {''.join(cards)}
  <div style="margin:24px 0;display:flex;gap:12px">
    <a class="btn" href="/">Hacer otro examen</a>
  </div>
</div>"""
    return page("Resultado del examen", body)


# --------------------------------------------------------------------------- #
# Servidor
# --------------------------------------------------------------------------- #
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # silencia el log por request
        pass

    def _send(self, body: bytes, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _redirect(self, location: str) -> None:
        self.send_response(303)
        self.send_header("Location", location)
        self.end_headers()

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            self._send(home_page())
        elif path.startswith("/exam/"):
            token = path[len("/exam/"):]
            exam = EXAMS.get(token)
            if exam:
                self._send(exam_page(token, exam))
            else:
                self._redirect("/")
        else:
            self._send(page("No encontrado", '<div class="wrap"><div class="card">'
                            '<h1>404</h1><p><a href="/">Volver al inicio</a></p></div></div>'), 404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length", 0) or 0)
        raw = self.rfile.read(length).decode("utf-8") if length else ""
        form = parse_qs(raw, keep_blank_values=True)

        if path == "/start":
            category = (form.get("category", [""])[0] or "").lower()
            if category not in CATEGORIES:
                self._redirect("/")
                return
            token = build_exam(category)
            self._redirect(f"/exam/{token}")
        elif path.startswith("/submit/"):
            token = path[len("/submit/"):]
            exam = EXAMS.get(token)
            if not exam:
                self._redirect("/")
                return
            report = grade(exam, form)
            self._send(results_page(exam, report))
        else:
            self._redirect("/")


def _find_server() -> ThreadingHTTPServer:
    try:
        return ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:
        return ThreadingHTTPServer((HOST, 0), Handler)  # puerto libre que elija el SO


def main() -> int:
    if not CATEGORIES:
        sys.stderr.write(f"No se hallaron bancos en {BANCOS_DIR}/\n")
        return 1

    server = _find_server()
    host, port = server.server_address[0], server.server_address[1]
    url = f"http://{host}:{port}/"
    cats = ", ".join(CATEGORY_LABELS.get(c, c.title()) for c in CATEGORIES)
    print(f"Examen simulado en {url}")
    print(f"Categorías disponibles: {cats}")
    print("Abriendo el navegador… (Ctrl+C para detener)")

    threading.Timer(0.7, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor detenido.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
