"""Spanish pages: /es/ (schedule) and /es/pelea/<slug>/ (one page per fight).

Each Spanish page points to its English twin with hreflang, and the other way around.
Times are shown in the visitor's own time zone once the page loads; the plain HTML
carries Mexico City and US Eastern times for search engines.
News stays in English (it is written from English-language interviews).
"""
import datetime as dt
import json
import re
import shutil
from zoneinfo import ZoneInfo

import pages as P

ES = P.SITE / "es"
DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
          "octubre", "noviembre", "diciembre"]
CATS = {"boxing": "Boxeo", "ufc": "UFC", "pfl": "PFL", "one": "ONE", "bkfc": "Boxeo a puño limpio",
        "misfits": "Misfits", "k1": "Kickboxing", "rizin": "RIZIN"}
ZONES = [("Ciudad de México", "America/Mexico_City"), ("Bogotá y Lima", "America/Bogota"),
         ("Puerto Rico", "America/Puerto_Rico"), ("Buenos Aires", "America/Argentina/Buenos_Aires"),
         ("Madrid", "Europe/Madrid"), ("EE. UU. Este (ET)", "America/New_York"),
         ("EE. UU. Pacífico (PT)", "America/Los_Angeles")]


def fecha(d):
    day = dt.date.fromisoformat(d)
    return f"{DAYS[day.weekday()]} {day.day} de {MONTHS[day.month - 1]} de {day.year}"


def corta(d):
    """'2026-12-05' -> 'sáb 5 dic' (for page titles)."""
    day = dt.date.fromisoformat(d)
    return f"{DAYS[day.weekday()][:3]} {day.day} {MONTHS[day.month - 1][:3]}"


def hora(utc, zone, with_day=False):
    t = dt.datetime.fromisoformat(utc.replace("Z", "+00:00")).astimezone(ZoneInfo(zone))
    h = t.strftime("%H:%M")
    return f"{DAYS[t.weekday()]} {t.day} de {MONTHS[t.month - 1]}, {h}" if with_day else h


LABS = {"Main card": "Cartelera principal", "Card start": "Inicio de la función", "Prelims": "Preliminares",
        "Ringwalks, reported": "Salida al ring (reportada)", "Ringwalks, approx.": "Salida al ring (aprox.)", "Ringwalks": "Salida al ring", "Main event": "Pelea estelar",
        "Event start": "Inicio del evento", "Card start, approx.": "Inicio de la función (aprox.)",
        "Main card, approx.": "Cartelera principal (aprox.)", "Start, approx.": "Inicio (aprox.)", "Doors": "Apertura de puertas"}
WEIGHTS = [("Light Heavyweight", "Peso semipesado"), ("Heavyweight", "Peso pesado"), ("Cruiserweight", "Peso crucero"),
           ("Super Middleweight", "Peso supermediano"), ("Middleweight", "Peso mediano"), ("Super Welterweight", "Peso superwélter"),
           ("Welterweight", "Peso wélter"), ("Super Lightweight", "Peso superligero"), ("Lightweight", "Peso ligero"),
           ("Super Featherweight", "Peso superpluma"), ("Featherweight", "Peso pluma"), ("Super Bantamweight", "Peso supergallo"),
           ("Bantamweight", "Peso gallo"), ("Super Flyweight", "Peso supermosca"), ("Flyweight", "Peso mosca"),
           ("Minimumweight", "Peso mínimo"), ("Strawweight", "Peso paja"), ("Rounds", "asaltos"), ("rounds", "asaltos"),
           ("Undisputed", "Indiscutido")]


def tag_es(t):
    for a, b in WEIGHTS:          # longest names come first, so "Light Heavyweight" wins over "Heavyweight"
        t = re.sub(rf"\b{a}\b", b, t)
    return re.sub(r"\b([A-Z][\w/]*) [Tt]itles?\b", r"título \1", t).replace("Title fight", "Pelea por título").replace("Title", "Título")


def es_url(f):
    return f"/es/pelea/{P.page_slug(f)}/"


def en_url(f):
    return f"/fight/{P.page_slug(f)}/"


JS = P.JS.replace('"en-US"', '"es"').replace('" · your time ("', '" · tu hora ("') \
    .replace('"ON NOW"', '"EN VIVO"').replace('" TO GO"', '" PARA EMPEZAR"')

CARD_WORDS = [("<h2>Full card</h2>", "<h2>Cartelera completa</h2>"), (">Main event<", ">Pelea estelar<"),
              (">Co-main<", ">Coestelar<"), (">Title<", ">Título<"),
              ("Bouts to be announced", "Peleas por anunciar"), (">Main card", ">Cartelera principal"),
              (">Early prelims", ">Preliminares tempranas"), (">Prelims", ">Preliminares"),
              (">Announced so far", ">Anunciadas hasta ahora"), (">Main event ", ">Pelea estelar ")]


def card_es(f):
    html = P.card_html(f)
    for a, b in CARD_WORDS:
        html = html.replace(a, b)
    html = re.sub(r'(<small class=res>[^<]*?) by ', r'\1 por ', html)
    html = re.sub(r'(<small class=res>[^<]*?), round ', r'\1, asalto ', html)
    html = html.replace("<small class=res>Draw", "<small class=res>Empate").replace("<small class=res>No contest", "<small class=res>Sin decisión")
    return html


def result_es(b, res):
    if not res:
        return ""
    if res.get("w") == "d":
        return "Empate"
    if res.get("w") == "nc":
        return "Sin decisión"
    win = b[0] if res.get("w") == "a" else b[2]
    return f"Ganó {win} por {res.get('m', 'decisión')}" + (f" en el asalto {res['r']}" if res.get("r") else "")


def head(title, desc, url, en, image=None, ld=()):
    lds = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in ld)
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{P.e(title)}</title>
<meta name="description" content="{P.e(desc)}">
<link rel="canonical" href="{P.BASE}{url}">
<link rel="alternate" hreflang="es" href="{P.BASE}{url}">
<link rel="alternate" hreflang="en" href="{P.BASE}{en}">
<link rel="alternate" hreflang="x-default" href="{P.BASE}{en}">
<meta name="theme-color" content="#0F0E0C">
<meta property="og:type" content="website"><meta property="og:site_name" content="FightWhen"><meta property="og:locale" content="es_MX">
<meta property="og:url" content="{P.BASE}{url}"><meta property="og:title" content="{P.e(title)}">
<meta property="og:description" content="{P.e(desc)}"><meta property="og:image" content="{image or P.BASE + '/og.png'}">
<meta name="twitter:card" content="summary_large_image">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Anton&family=Inter:wght@400;500;600;700&family=IBM+Plex+Mono:wght@600&display=swap" rel="stylesheet">
{lds}
<style>{P.CSS}
.lang{{margin-left:auto;margin-right:14px;color:var(--soft);font-size:14px;text-decoration:none}}.lang:hover{{color:#F2EBDD}}
.sched{{list-style:none;margin:18px 0 0;padding:0;display:grid;gap:10px}}
.sched a{{display:grid;grid-template-columns:3.4em 1fr auto;gap:14px;align-items:center;background:#1B1915;border-radius:14px;padding:12px 16px;text-decoration:none;color:#F2EBDD}}
.sched .d{{font-family:Anton,Impact,sans-serif;font-size:26px;line-height:1;text-align:center}}.sched .d small{{display:block;font:600 10px Inter,sans-serif;color:var(--soft);letter-spacing:.08em;text-transform:uppercase;margin-top:4px}}
.sched b{{display:block;font-size:16px}}.sched span{{color:var(--soft);font-size:13px}}
.sched .t{{text-align:right;font-weight:700;white-space:nowrap}}.sched .t small{{display:block;color:var(--soft);font-weight:500;font-size:12px}}
@media(max-width:520px){{.sched a{{grid-template-columns:3em 1fr}}.sched .t{{grid-column:2;text-align:left}}}}
</style>
</head>
<body>
"""


def nav(en):
    return (f'<nav><div class="wrap"><a class="logo" href="/es/">{P.LOGO}<span>Fight<b>When</b></span></a>'
            f'<a class="lang" href="{en}" hreflang="en" lang="en">English</a>'
            f'<a class="all" href="/es/">Todas las peleas</a></div></nav>')


def watch_es(f):
    return P.watch_html(f).replace("Broadcaster not announced yet. We add it as soon as two sources confirm it.",
                                   "Transmisión por anunciar. La agregamos en cuanto dos fuentes la confirman.") \
        .replace("United States", "Estados Unidos").replace("United Kingdom", "Reino Unido")


def fight_page(f, others, image):
    name = P.short_name(f)
    sport = CATS.get(f["c"], f["c"].upper())
    utc = f.get("utc")
    main_b = next((s["b"][0] for s in f.get("card", []) if s.get("b")), None)
    res = main_b[5].get("res") if main_b and len(main_b) > 5 and isinstance(main_b[5], dict) else None
    result = result_es(main_b, res) if res else ""
    watch = f.get("w") if f.get("w") and f["w"] != "TBA" else ""
    if utc:
        answer = (f"{f['f']} empieza a las {hora(utc, 'America/Mexico_City')} (hora de Ciudad de México) / "
                  f"{hora(utc, 'America/New_York')} ET el {fecha(f['d'])}")
        big = (f'<p class="big" data-utc="{P.e(utc)}" data-fmt="time">{hora(utc, "America/Mexico_City")} CDMX</p>'
               f'<p class="lab2" data-utc="{P.e(utc)}" data-fmt="day">{P.e(hora(utc, "America/Mexico_City", True))}</p>'
               f'<p class="lab2">{P.e(LABS.get(f.get("lab") or "", f.get("lab") or "Inicio"))}</p>')
        zones = '<ul class="zones">' + "".join(f'<li><span>{P.e(z)}</span><b>{hora(utc, tz)}</b></li>' for z, tz in ZONES) + "</ul>"
        cd = f'<p class="cd" data-cd="{P.e(utc)}"></p>'
    else:
        answer = f"{f['f']} es el {fecha(f['d'])}. La hora aún no se ha anunciado"
        big = f'<p class="big">Hora por anunciar</p><p class="lab2">{P.e(fecha(f["d"]))}</p>'
        zones = '<p class="muted">Agregamos la hora en cuanto dos fuentes la confirman.</p>'
        cd = ""
    title = (f"¿A qué hora es {name}? {hora(utc, 'America/Mexico_City')} CDMX / {hora(utc, 'America/New_York')} ET, {corta(f['d'])} | FightWhen"
             if utc else f"¿A qué hora es {name}? {corta(f['d'])}, horario y dónde ver | FightWhen")
    h1 = f"¿A qué hora es {name}?"
    desc = f"{answer}{', en ' + watch if watch else ''}. Cartelera completa y dónde ver, en tu zona horaria."
    qa = []
    if result:
        title = f"Resultado de {name}: {result} | FightWhen"
        h1 = f"Resultado de {name}"
        answer = f"{result}. {f['f']} fue el {fecha(f['d'])}"
        desc = f"{answer}. Resultados de toda la cartelera."
        qa.append((f"¿Quién ganó {name}?", result + "."))
    else:
        qa.append((f"¿A qué hora es {name}?", answer + "."))
        if utc:
            qa.append((f"¿A qué hora es {name} en México?", f"{hora(utc, 'America/Mexico_City', True)}, hora de Ciudad de México."))
            qa.append((f"¿A qué hora es {name} en España?", f"{hora(utc, 'Europe/Madrid', True)}, hora peninsular."))
            qa.append((f"¿A qué hora es {name} en Argentina?", f"{hora(utc, 'America/Argentina/Buenos_Aires', True)}, hora de Buenos Aires."))
            qa.append((f"¿A qué hora es {name} en Colombia?", f"{hora(utc, 'America/Bogota', True)}, hora de Bogotá."))
    if watch:
        qa.append((f"¿Dónde ver {name}?", f"{f['f']} se transmite por {watch}{' (' + f['wp'] + ')' if f.get('wp') else ''}."))
    if main_b and not result:
        qa.append((f"¿Quién pelea en {name}?", f"La pelea estelar es {main_b[0]} vs {main_b[2]}."))
    faq = "<section><h2>Preguntas</h2>" + "".join(
        f"<details><summary>{P.e(q)}</summary><p>{P.e(a)}</p></details>" for q, a in qa) + "</section>"
    more = "".join(f'<li><a href="{es_url(o)}">{P.e(P.short_name(o))}</a><small>{P.e(fecha(o["d"]))}</small></li>' for o in others)
    url = es_url(f)
    ld = [{"@context": "https://schema.org", "@type": "SportsEvent", "name": f["f"], "url": P.BASE + url,
           "startDate": utc or f["d"], "inLanguage": "es", "description": desc,
           "location": {"@type": "Place", "name": f.get("v") or "Por anunciar", "address": f.get("v") or "Por anunciar"}},
          {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
              {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in qa]}]
    cal = "" if result else (
        f'<div class="calbtns"><a class="cbtn" href="/fight/{P.e(P.page_slug(f))}/fight.ics">Agregar al calendario</a>'
        f'<a class="cbtn" href="{P.e(__import__("cal").google_link(f))}" target="_blank" rel="noopener">Google Calendar</a></div>')
    return head(title, desc, url, en_url(f), image, ld) + nav(en_url(f)) + f"""<main class="wrap">
<p class="kick">{P.e(sport)}{' · ' + P.e(tag_es(f['t'])) if f.get('t') else ''}</p>
<h1>{P.e(h1)}</h1>
<p class="dek">{P.e(answer)}.</p>
<div class="ticket"><div class="in">{big}{cd}</div></div>
{cal}
<p class="where">{P.e(f.get('v') or 'Sede por anunciar')}</p>
<section><h2>Hora en tu país</h2>{zones}</section>
<section class="box" id="watch"><h2>Dónde ver</h2>{watch_es(f)}</section>
{card_es(f)}
{faq}
<section><h2>Más peleas</h2><ul class="more">{more}</ul></section>
<p class="muted foot">Las horas se muestran en tu zona horaria al cargar la página. Las salidas al ring son aproximadas. Cada dato se confirma con dos fuentes antes de publicarse. <a href="/es/">FightWhen</a> · ¿Cuándo es la pelea?</p>
</main>
<script>{JS}</script>
</body>
</html>
"""


def home(fights, today):
    now = dt.datetime.now(dt.timezone.utc)
    rows = []
    for f in fights:
        if f.get("d", "") < today:
            continue
        name = P.short_name(f)
        day = dt.date.fromisoformat(f["d"])
        t = (f'<span class="t"><b data-utc="{P.e(f["utc"])}" data-fmt="time">{hora(f["utc"], "America/Mexico_City")} CDMX</b>'
             f'<small>{P.e(f.get("w") if f.get("w") and f["w"] != "TBA" else "TV por anunciar")}</small></span>') if f.get("utc") else \
            f'<span class="t">Hora por anunciar<small>{P.e(f.get("w") if f.get("w") and f["w"] != "TBA" else "TV por anunciar")}</small></span>'
        rows.append(f'<li><a href="{es_url(f)}"><span class="d">{day.day}<small>{MONTHS[day.month - 1][:3]} · {DAYS[day.weekday()][:3]}</small></span>'
                    f'<span><b>{P.e(name)}</b><span>{P.e(CATS.get(f["c"], f["c"]))} · {P.e(f.get("v") or "Sede por anunciar")}</span></span>{t}</a></li>')
    title = "FightWhen · Horarios de boxeo y UFC en tu zona horaria"
    desc = ("¿A qué hora es la pelea? Horarios de boxeo, UFC, PFL y más en tu zona horaria, con dónde ver cada pelea. "
            "Todo confirmado con dos fuentes.")
    return head(title, desc, "/es/", "/") + nav("/") + f"""<main class="wrap">
<h1>¿Cuándo es la pelea?</h1>
<p class="dek">Horarios en tu zona horaria, dónde ver y resultados. Todo se confirma antes de publicarse. Las noticias están en inglés, en la <a href="/" hreflang="en">página en inglés</a>.</p>
<ul class="sched">{"".join(rows)}</ul>
<p class="muted foot">Las horas se muestran en tu zona horaria al cargar la página. <a href="/" hreflang="en">English</a></p>
</main>
<script>{JS}</script>
</body>
</html>
"""


def build(fights, upcoming, images):
    """Writes the Spanish pages. Returns their URLs for the sitemap."""
    if ES.exists():
        shutil.rmtree(ES)
    today = dt.date.today().isoformat()
    since = (dt.date.today() - dt.timedelta(days=30)).isoformat()
    urls = []
    (ES).mkdir(parents=True, exist_ok=True)
    (ES / "index.html").write_text(home(sorted(fights, key=lambda f: (f["d"], f.get("utc") or "")), today))
    urls.append((f"{P.BASE}/es/", today))
    for f in fights:
        if not f.get("id") or not f.get("d") or "/" in f["id"] or f["d"] < since:
            continue
        d = ES / "pelea" / P.page_slug(f)
        d.mkdir(parents=True, exist_ok=True)
        others = [o for o in upcoming if o["id"] != f["id"]][:5]
        d.joinpath("index.html").write_text(fight_page(f, others, images.get(f["id"])))
        urls.append((f"{P.BASE}{es_url(f)}", today))
    return urls
