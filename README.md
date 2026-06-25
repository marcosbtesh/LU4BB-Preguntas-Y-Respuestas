# Preguntas y Respuestas — Examen de Radioaficionado

Herramientas para estudiar para el examen de radioaficionado (categorías
**Novicio**, **General** y **Superior**) a partir de los bancos oficiales de
preguntas.

Incluye dos cosas:

1. **Examen simulado** (`exam.py`) — una página web local para rendir un examen
   de práctica y corregirlo automáticamente.
2. **PDFs de clave de respuestas** (`main.py`) — genera un PDF por banco con las
   respuestas correctas ya marcadas y la explicación en un desplegable.

---

## Requisitos

- **Python 3** (no necesitás nada más para el examen simulado).
- Para generar los PDF hace falta la librería `reportlab` (ver más abajo).

> En Mac/Linux usá el comando `python3`. En Windows suele ser `python`.

---

## 1) Examen simulado (lo más usado)

Abrí una terminal en la carpeta del proyecto y ejecutá **un solo comando**:

```bash
python3 exam.py
```

Se abre el navegador solo. Si no se abre, copiá la dirección que aparece en la
terminal (por ejemplo `http://127.0.0.1:8000/`) y pegala en tu navegador.

**Cómo funciona:**

1. Elegís la **categoría** (Novicio / General / Superior).
2. Rendís **30 preguntas** al azar: 15 de Técnica + 15 de Reglamentación.
   - Durante el examen **no hay pistas** ni se muestran las respuestas.
   - Algunas preguntas pueden tener **más de una respuesta correcta**.
3. Apretás **“Enviar y corregir”**.
4. Ves el resultado:
   - Si **aprobaste** o no (se aprueba con **70%**).
   - Tu **puntaje** total.
   - La **corrección pregunta por pregunta**: cuáles estuvieron bien, mal o a
     medias, con la **explicación y la pista/recurso** de cada una.

> Las preguntas de opción múltiple dan **puntaje parcial**: marcar todas las
> correctas (y ninguna incorrecta) vale 1; cada error o cada correcta sin marcar
> baja el puntaje de esa pregunta.

Para detener el servidor, volvé a la terminal y apretá **Ctrl + C**.

---

## 2) Generar los PDF (clave de respuestas)

Estos PDF muestran **todas** las preguntas con la respuesta correcta tildada y
resaltada, más un desplegable con la explicación. Sirven como material de
consulta (no para autoevaluarse).

Una sola vez, instalá la dependencia:

```bash
pip install -r requirements.txt
```

Después, generá los PDF:

```bash
python3 main.py
```

Los archivos quedan en la carpeta **`output/`** (uno por banco, por ejemplo
`output/general-tecnica.pdf`).

> Los desplegables de explicación se abren mejor en **Adobe Acrobat Reader**.
> Las respuestas marcadas se ven en cualquier visor (incluida la Vista Previa de
> Mac y el navegador).

---

## Estructura del proyecto

```
Bancos/                # Bancos de preguntas (archivos .txt de origen)
  General/  Novicio/  Superior/
exam.py                # Examen simulado (app web, sin dependencias)
main.py                # Generador de PDF (necesita reportlab)
bank.py                # Lector de los bancos (compartido por exam.py y main.py)
requirements.txt       # Dependencias para los PDF
output/                # PDF generados (se crea al correr main.py)
```

---

## Formato de los bancos (`Bancos/**/*.txt`)

Por si querés corregir o agregar preguntas:

```
# Capítulo I – ...        ← título de sección (sólo comentario)
1. ¿Pregunta...?          ← enunciado (también admite I.1, PBG.3, etc.)
a) Opción incorrecta
*b) Opción correcta        ← el asterisco (*) marca la respuesta correcta
c) Otra opción
> Explicación de la respuesta.
@ https://enlace-opcional  ← recurso o pista (opcional)
```

- Podés poner **varios** asteriscos si la pregunta tiene más de una respuesta
  correcta.
- Las líneas que empiezan con `#` son comentarios.

---

## Problemas frecuentes

- **`python3: command not found`** → probá con `python`.
- **El navegador no abre solo** → copiá la dirección que muestra la terminal.
- **`No module named 'reportlab'`** (sólo al generar PDF) →
  `pip install -r requirements.txt`.

---

Los bancos de preguntas son una transcripción **CC-BY** realizada por
Jose Luis **LU1BA**.
