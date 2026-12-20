"""Disegna le slide del carosello (1080x1350, formato 4:5) a partire da un post in coda."""

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

import images

W, H = 1080, 1350
MARGIN = 100
FONTS = Path(__file__).resolve().parent / "fonts"
_font_cache = {}


MONO, HL, SCIENCE = False, None, False   # bianco e nero (config «mono»): HL = colore speciale del tipo di post, solo per le evidenziazioni
EDITORIAL = False      # impostato da render_carousel (config «design_v3»): stile editoriale da rivista scientifica


def _brand_v4_flag():
    import json
    import os
    if os.environ.get("BRAND_V4") is not None:
        return os.environ["BRAND_V4"] not in ("", "0", "false")
    try:
        return bool(json.loads((Path(__file__).resolve().parent / "config.json").read_text(encoding="utf-8")).get("brand_v4"))
    except Exception:
        return False


BRAND_V4 = _brand_v4_flag()   # logo definitivo (indipendente dalla linea) ed etichette delle rubriche (config «brand_v4»)
# colori delle linee nel brand v4 e nome della rubrica in copertina (quadrante del simbolo: 0 alto-sx, 1 alto-dx,
# 2 basso-sx, 3 basso-dx)
V4_ACCENT = {"methods": "#88B0F8", "science": "#FFFFFF", "grant": "#F8B048", "positions": "#8858F0"}   # colori del logo v3 per rubrica (Latest Science bianco)
GRANT_KICKER = "FUNDING FOR CLINICAL RESEARCH"     # etichetta della copertina dei bandi (9/11)
V4_RUBRIC = {"methods": ("DESIGN, REPORTING & APPRAISAL", 0), "science": ("LATEST SCIENCE", 3),
             "grant": ("FUNDING FOR CLINICAL RESEARCH", 1), "positions": ("ACADEMIC POSITIONS FOR CLINICAL RESEARCHERS", 2)}


AZURES = ["#6EC1FF", "#7AB8FF", "#5FD0F2", "#8AB4FF", "#66C7E8"]     # azzurrini: uno per post, stabile


def post_line(post):
    """Linea del post: grant, positions, science (Clinical Insights), methods (metodologia e Checklist), special."""
    k = post.get("kind")
    if k in ("grant", "positions"):
        return k
    if k:
        return "special"
    return "science" if post.get("rubric") == "Clinical Insights" else "methods"


def azure_for(post):
    import hashlib
    return AZURES[int(hashlib.md5(str(post.get("id") or post.get("title")).encode()).hexdigest(), 16) % len(AZURES)]


def _mix(hexc, to, f):
    a = [int(hexc.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    return tuple(int(a[i] + (to[i] - a[i]) * f) for i in range(3))


def _hl_tints(dark, alpha):
    """Quattro tinte dei cubetti nel colore del tipo di post (HL): scure e sature su fondo nero, chiare su fondo bianco."""
    base = tuple(int(HL.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    if dark:
        return [_mix(HL, (10, 10, 10), 0.72) + (alpha,), _mix(HL, (10, 10, 10), 0.55) + (alpha,), base + (130,), base + (100,)]
    return [_mix(HL, (255, 255, 255), 0.45) + (alpha,), _mix(HL, (255, 255, 255), 0.25) + (220,), base + (170,), base + (110,)]


def HLT(on_dark=True, fallback=None):
    """Colore del testo «speciale» (numeri, etichette, titoletti): nel bianco e nero è il colore del tipo di post."""
    return hlc(on_dark, fallback) if (MONO and HL) else fallback


def _ld():
    return "#2E2E2E" if MONO else "#2A4058"


def _ll():
    return "#CFCFCF" if MONO else "#C9D6DF"


def HLC(c):
    """Colore delle evidenziazioni di testo: quello del tipo di post nel bianco e nero, altrimenti l'accento."""
    return HL if (MONO and HL) else c["accent"]


def hlc(dark, fallback):
    """Colore delle parole chiave nei titoli (su fondo scuro o chiaro)."""
    if not (MONO and HL):
        return fallback
    if dark:
        return HL
    import colorsys
    r, g, b = (int(HL.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    h, l, sat = colorsys.rgb_to_hls(r, g, b)         # stesso colore, più scuro e saturo: leggibile su fondo bianco
    if sat < 0.15:                                   # bianco o grigio (Latest Science): su fondo chiaro diventa nero,
        return "#0A0A0A"                             # non un rosso scuro inventato dalla tinta 0 del bianco
    return "#%02x%02x%02x" % tuple(int(v * 255) for v in colorsys.hls_to_rgb(h, 0.38, max(sat, 0.75)))


def pill_colors(c, dark):
    """(fondo, testo) delle etichette: nel bianco e nero seguono il tema della copertina."""
    if MONO and HL:
        if dark:
            return HL, "#0A0A0A"                 # etichetta piena nel colore del tipo, testo nero
        return hlc(False, HL), "#FFFFFF"
    if MONO and not dark:
        return c["background"], "#FFFFFF"
    return c["accent"], c["background"]


def H_(weight):
    """Peso dei titoli: serif nello stile editoriale, altrimenti Inter come prima."""
    return "Serif" + weight if EDITORIAL else weight


def font(weight, size):
    key = (weight, size)
    if key not in _font_cache:
        path = f"SourceSerif4-{weight[5:]}.ttf" if weight.startswith("Serif") else f"Inter-{weight}.ttf"
        _font_cache[key] = ImageFont.truetype(str(FONTS / path), size)
    return _font_cache[key]


def wrap(draw, text, fnt, max_w):
    lines = []
    for para in text.split("\n"):
        line = ""
        for word in para.split():
            test = f"{line} {word}".strip()
            if draw.textlength(test, font=fnt) <= max_w:
                line = test
            else:
                if line:
                    lines.append(line)
                line = word
        lines.append(line)
    return lines


def fit(draw, text, weight, start, minimum, max_w, max_h, spacing):
    """Riduce il corpo del testo finché non entra nello spazio disponibile."""
    size = start
    while True:
        fnt = font(weight, size)
        lines = wrap(draw, text, fnt, max_w)
        too_wide = any(draw.textlength(l, font=fnt) > max_w for l in lines)   # una parola lunga non deve uscire dal margine
        if (len(lines) * size * spacing <= max_h and not too_wide) or (size <= minimum and not too_wide) \
                or size <= int(minimum * 0.7):
            return fnt, lines, size              # una parola troppo lunga fa scendere sotto il minimo, mai fuori slide
        size -= 2


def draw_lines(draw, lines, fnt, size, x, y, color, spacing):
    for line in lines:
        draw.text((x, y), line, font=fnt, fill=color)
        y += size * spacing
    return y


PAPER, INK_MUTED = "#F3F6F9", "#5B7186"          # copertina e chiusura «in negativo»
DARK_ACCENT = {"#3DD9C1": "#1C8C7B", "#FFB547": "#A86A12", "#A78BFA": "#6D4FD8", "#FF7A59": "#C2410C"}   # accento leggibile su fondo chiaro


def _norm_word(w):
    return "".join(ch for ch in w.lower() if ch.isalnum())


def _highlight_span(words, phrase):
    """Indici delle parole di `words` che formano `phrase` (confronto senza punteggiatura e maiuscole)."""
    target = [_norm_word(w) for w in (phrase or "").split() if _norm_word(w)]
    if not target:
        return set()
    norm = [_norm_word(w) for w in words]
    for i in range(len(norm) - len(target) + 1):
        if norm[i:i + len(target)] == target:
            return set(range(i, i + len(target)))
    return set()


def draw_rich(draw, text, phrase, fnt, size, x, y, max_w, color, spacing, mark, mark_text=None, half=False):
    """Scrive il testo a capo come draw_lines ed evidenzia `phrase` con un rettangolo colore `mark`.
    half=True: evidenziatore sulla metà bassa delle lettere (fondo chiaro); altrimenti a tutta altezza
    con il testo evidenziato in `mark_text` (fondo scuro, per il contrasto)."""
    words = text.split()
    marked = _highlight_span(words, phrase)
    lines, line = [], []
    for i, w in enumerate(words):
        test = " ".join(words[j] for j in line + [i])
        if line and draw.textlength(test, font=fnt) > max_w:
            lines.append(line)
            line = [i]
        else:
            line.append(i)
    if line:
        lines.append(line)
    space = draw.textlength(" ", font=fnt)
    for line in lines:
        xs, cx = {}, x
        for i in line:
            xs[i] = (cx, cx + draw.textlength(words[i], font=fnt))
            cx = xs[i][1] + space
        run = [i for i in line if i in marked]
        if run:
            x0, x1 = xs[run[0]][0] - 8, xs[run[-1]][1] + 8
            top, bottom = (y + size * .55, y + size * 1.1) if half else (y + size * .08, y + size * 1.16)
            draw.rectangle((x0, top, x1, bottom), fill=mark)
        for i in line:
            fill = mark_text if (i in marked and mark_text and not half) else color
            draw.text((xs[i][0], y), words[i], font=fnt, fill=fill)
        y += size * spacing
    return y


def source_line(draw, slide, cfg):
    """Citazione breve (es. «Bang et al., 2004») sopra il piè di pagina."""
    if slide.get("source"):
        f = font("Regular", 26)
        draw.text((MARGIN, H - 165), f"Source: {slide['source']}"[:80], font=f, fill=cfg["colors"]["muted"])


ASSETS = Path(__file__).resolve().parent / "assets"
_logo_cache = {}


LOGO_ACCENT = None     # colore del tipo di post per il logo v3 (impostato da set_mono / storie / reel)
LOGO_NAMES = ("logo-symbol", "logo-symbol-light", "logo-wordmark", "logo-wordmark-light")


def logo_v3(name, height):
    """Logo v3 nel colore del tipo: «-light» = su fondo scuro (scritta bianca), altrimenti su fondo chiaro."""
    import logo
    light = name.endswith("-light")
    acc = LOGO_ACCENT or "#3DD9C1"
    if not light:                          # su fondo chiaro: stesso colore, più scuro e leggibile
        import colorsys
        r, g, b = (int(acc.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
        h, l, sat = colorsys.rgb_to_hls(r, g, b)
        if sat < 0.15:                     # bianco (Latest Science) su fondo chiaro: logo nero, non un rosso inventato
            acc = "#1A1A1A"
        else:
            acc = "#%02x%02x%02x" % tuple(int(v * 255) for v in colorsys.hls_to_rgb(h, min(l, 0.42), max(sat, 0.6)))
    ink = logo.INK_LIGHT if light else logo.INK_DARK
    return (logo.symbol if "symbol" in name else logo.wordmark)(acc, ink, int(height))


def paste_logo(img, name, x, y, height=None, width=None):
    """Incolla assets/<name>.png (trasparente) alto `height` o largo `width`; restituisce (larghezza, altezza).
    Con lo stile editoriale (design_v3) simbolo e scritta sono il logo v3 nel colore del tipo di post."""
    if EDITORIAL and name in LOGO_NAMES and (height or width):
        if not height:
            ref = logo_v3(name, 200)
            height = width * ref.height / ref.width
        if "wordmark" in name:             # nel logo v3 la scritta è alta quasi quanto il simbolo: stessa linea mediana
            h2 = height * 1.3
            y, height = y + height / 2 - h2 / 2, h2
        lg = logo_v3(name, height)
        img.paste(lg, (int(x), int(y)), lg)
        return lg.size
    path = ASSETS / f"{name}.png"
    if not path.exists():
        return None
    key = (name, height, width)
    if key not in _logo_cache:
        logo = Image.open(path).convert("RGBA")
        ratio = (height / logo.height) if height else (width / logo.width)
        _logo_cache[key] = logo.resize((round(logo.width * ratio), round(logo.height * ratio)), Image.LANCZOS)
    logo = _logo_cache[key]
    img.paste(logo, (int(x), int(y)), logo)
    return logo.size


def logo_lockup(img, d, x, y, cfg, light=False):
    """Simbolo e scritta affiancati (copertina). Senza i file del logo usa il monogramma provvisorio."""
    suffix = "-light" if light else ""
    size = paste_logo(img, f"logo-symbol{suffix}", x, y, height=170)
    if not size:
        logo_mark(img, d, x, y, 72, cfg["colors"]["background"], PAPER, cfg)
        return 72
    paste_logo(img, f"logo-wordmark{suffix}", x + size[0] + 24, y + 22, height=126)
    return 170


def logo_mark(img, d, x, y, size, fg, bg, cfg):
    """Logo in alto a sinistra: il file indicato in config «logo_path», altrimenti un monogramma provvisorio."""
    path = Path(__file__).resolve().parent / (cfg.get("logo_path") or "logo.png")
    if path.exists():
        logo = Image.open(path).convert("RGBA")
        logo.thumbnail((size, size), Image.LANCZOS)
        img.paste(logo, (x, y), logo)
        return
    d.ellipse((x, y, x + size, y + size), fill=fg)
    f = font("ExtraBold", int(size * 0.34))
    d.text((x + (size - d.textlength("CRC", font=f)) / 2, y + size * 0.3), "CRC", font=f, fill=bg)


def editorial_chrome(d, cfg, dark, c, n=None):
    """Testata da rivista: nome in maiuscoletto con filetto sotto, e filetto sopra il piè di pagina."""
    ink = c["muted"] if dark else INK_MUTED
    rule = ("#2E2E2E" if dark else "#CFCFCF") if MONO else ("#2A4058" if dark else "#C9D4DE")
    acc = c["accent"] if dark else DARK_ACCENT.get(c["accent"], c["background"])
    kf = font("Bold", 24)
    d.text((MARGIN, 38), cfg["brand_name"].upper(), font=kf, fill=HLT(dark, acc) or acc)
    if RUBRIC_FOOT:                        # nome di sezione della rubrica, a destra nella testata
        tf = font("SerifItalic", 30)
        tg = RUBRIC_FOOT["tagline"]
        d.text((W - MARGIN - d.textlength(tg, font=tf), 32), tg, font=tf, fill=ink)
    d.line((MARGIN, 84, W - MARGIN, 84), fill=rule, width=2)
    d.line((MARGIN, H - 134, W - MARGIN, H - 134), fill=rule, width=2)


def light_canvas(cfg, index, total):
    c = cfg["colors"]
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 14), fill=HL if (BRAND_V4 and HL) else c["accent"])   # v4: barra nel colore della rubrica
    if EDITORIAL and index > 1:
        editorial_chrome(d, cfg, False, c)
    foot = font("SemiBold", 30)
    d.text((MARGIN, H - 110), cfg["handle"], font=foot, fill=INK_MUTED)
    if total:                                  # total=None: immagine singola (Bluesky), senza numero di pagina
        page = f"{index}/{total}"
        d.text((W - MARGIN - d.textlength(page, font=foot), H - 110), page, font=foot, fill=INK_MUTED)
    return img, d


def canvas(cfg, index, total):
    c = cfg["colors"]
    img = Image.new("RGB", (W, H), "#FFFFFF" if SCIENCE else c["background"])
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 14), fill=HL if (BRAND_V4 and HL) else c["accent"])   # v4: barra nel colore della rubrica
    if EDITORIAL and index > 1:
        editorial_chrome(d, cfg, not SCIENCE, c)
    # piè di pagina: handle a sinistra, numero slide a destra
    foot = font("SemiBold", 30)
    d.text((MARGIN, H - 110), cfg["handle"], font=foot, fill=c["muted"])
    if total:
        page = f"{index}/{total}"
        d.text((W - MARGIN - d.textlength(page, font=foot), H - 110), page, font=foot, fill=c["muted"])
    return img, d



# ---------------------------------------------------------------- copertine «poster» (dal 27/10, stile B approvato)
# Titolo in maiuscolo con Anton (carattere stretto e pesante, licenza OFL), parole chiave nel colore del tipo di post,
# trama di cubetti come lo sfondo del sito. Tema scuro o chiaro a caso (stabile per post) per variare la griglia.
def poster_font(size):
    key = ("Anton", size)
    if key not in _font_cache:
        _font_cache[key] = ImageFont.truetype(str(FONTS / "Anton-Regular.ttf"), size)
    return _font_cache[key]


def poster_theme(post, cfg):
    """«dark» o «light»: config cover_theme = dark | light | random (a caso, ma sempre uguale per lo stesso post)."""
    mode = cfg.get("cover_theme", "random")
    if mode in ("dark", "light"):
        return mode
    import hashlib
    return "dark" if int(hashlib.md5(str(post.get("id") or post.get("title")).encode()).hexdigest(), 16) % 2 else "light"


CUBE_V2 = False        # impostato da render_carousel (config «cube_v2»)


GLOW = True            # strisciate luminose (config «glow»), impostato da render_carousel e dalle altre uscite
_Q = 4                 # risoluzione della mappa di occupazione (px)


def occupancy(img, keep_out=()):
    """Mappa (a celle di 4 px) delle zone occupate: pixel diversi dallo sfondo (testo, logo, immagini) e rettangoli
    `keep_out`, allargata di 16 px di margine. True = occupato."""
    import numpy as np
    arr = np.asarray(img.convert("RGB"), dtype=np.int32)
    sample = arr[::6, ::6].reshape(-1, 3)
    keys, counts = np.unique(sample[:, 0] * 65536 + sample[:, 1] * 256 + sample[:, 2], return_counts=True)
    top = int(keys[counts.argmax()])
    bg = np.array([top >> 16, (top >> 8) & 255, top & 255], dtype=np.int32)
    ink = np.abs(arr - bg).sum(axis=2) > 36                       # pixel diversi dallo sfondo = contenuto
    Q = _Q
    gh, gw = H // Q + 1, W // Q + 1
    pad = np.zeros((gh * Q, gw * Q), dtype=bool)
    pad[:H, :W] = ink
    occ = pad.reshape(gh, Q, gw, Q).any(axis=(1, 3))
    for k in keep_out:
        occ[max(0, int(k[1]) // Q):int(k[3]) // Q + 1, max(0, int(k[0]) // Q):int(k[2]) // Q + 1] = True
    occ[:5, :] = True                                              # barra d'accento in alto
    grown = occ.copy()
    for _ in range(7):                                             # margine minimo dal contenuto: 28 px
        g2 = grown.copy()
        g2[1:, :] |= grown[:-1, :]; g2[:-1, :] |= grown[1:, :]
        g2[:, 1:] |= grown[:, :-1]; g2[:, :-1] |= grown[:, 1:]
        grown = g2
    return grown


def _mixrgb(c, to, k):
    return tuple(int(c[i] + (to[i] - c[i]) * k) for i in range(3))


def glow_streaks(img, seed, accent, dark, grown=None, keep_out=(), density=1.0):
    """2–3 strisciate di pulviscolo luminoso (stile bokeh dorato) che colano nella pagina e riempiono le zone
    più vuote e più scure: polvere fine, scintille con alone, cerchi sfocati, qualche lampo a croce e cubetti
    quadrati mescolati alle particelle. Il percorso sceglie le zone con più spazio libero; nulla copre testo,
    logo o immagini (la mappa `grown` viene da `occupancy`). Colori: quello del tipo di post, la sua tinta chiara,
    bianco caldo. Su fondo chiaro: particelle scure e più discrete."""
    import math
    import random
    import numpy as np
    from PIL import ImageChops, ImageFilter
    if not GLOW:
        return img
    rnd = random.Random(f"glow-{seed}")
    if grown is None:
        grown = occupancy(img, keep_out)
    Q = _Q
    acc = tuple(int(accent.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    k = max(0.35, min(1.0, 0.45 + 0.55 * density))               # intensità: copertine piene, slide interne più leggere
    n_streaks = 3 if density >= 0.6 else 2
    free = ~grown
    ch, cw = (free.shape[0] // 4) * 4, (free.shape[1] // 4) * 4
    fc = free[:ch, :cw].reshape(ch // 4, 4, cw // 4, 4).mean(axis=(1, 3))          # celle di 16 px: quota di spazio libero
    r = 6                                                          # raggio di valutazione: ~100 px
    cs = np.pad(fc, ((r + 1, r), (r + 1, r))).cumsum(0).cumsum(1)
    loc = (cs[2 * r + 1:, 2 * r + 1:] - cs[:-2 * r - 1, 2 * r + 1:] - cs[2 * r + 1:, :-2 * r - 1]
           + cs[:-2 * r - 1, :-2 * r - 1])[:fc.shape[0], :fc.shape[1]] / float((2 * r + 1) ** 2)
    gy, gx = np.mgrid[0:fc.shape[0], 0:fc.shape[1]]

    def bez(t, p0, p1, p2, p3):
        u = 1 - t
        return (u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1])

    paths, weight = [], np.ones_like(loc)
    ts = np.linspace(0, 1, 70)
    for _ in range(n_streaks):
        best, best_s = None, -1
        for _ in range(90):
            if rnd.random() < 0.5:
                p0 = (-60, rnd.uniform(0.05, 0.95) * H); p3 = (W + 60, rnd.uniform(0.05, 0.95) * H)
            else:
                p0 = (rnd.uniform(0.05, 0.95) * W, -60); p3 = (rnd.uniform(0.05, 0.95) * W, H + 60)
            if rnd.random() < 0.3:
                p0, p3 = p3, p0
            p1 = (rnd.uniform(0.05, 0.95) * W, rnd.uniform(0.05, 0.95) * H)
            p2 = (rnd.uniform(0.05, 0.95) * W, rnd.uniform(0.05, 0.95) * H)
            pts = [bez(t, p0, p1, p2, p3) for t in ts]
            inside = [(x, y) for x, y in pts if 0 <= x < W and 0 <= y < H]
            if len(inside) < 40:
                continue
            sc = np.mean([loc[min(loc.shape[0] - 1, int(y) // 16), min(loc.shape[1] - 1, int(x) // 16)]
                          * weight[min(loc.shape[0] - 1, int(y) // 16), min(loc.shape[1] - 1, int(x) // 16)]
                          for x, y in inside]) * (len(inside) / len(pts)) ** 0.5
            if sc > best_s:
                best, best_s = (p0, p1, p2, p3), sc
        if best is None:
            continue
        paths.append(best)
        for t in ts:                                               # le strisce successive stanno lontane da questa
            x, y = bez(t, *best)
            d2 = ((gx * 16 + 8 - x) ** 2 + (gy * 16 + 8 - y) ** 2) / (2 * 230.0 ** 2)
            weight *= 1 - 0.85 * np.exp(-d2)

    light = (255, 244, 214)
    if dark:
        palette = [acc, acc, _mixrgb(acc, (255, 255, 255), 0.5), _mixrgb(acc, (255, 255, 255), 0.5), light, light]
        cubes_pal = [_mixrgb(acc, (0, 0, 0), 0.25), acc, _mixrgb(acc, (255, 255, 255), 0.35)]
    else:
        deep = _mixrgb(acc, (0, 0, 0), 0.35)
        palette = [deep, acc, acc, _mixrgb(acc, (0, 0, 0), 0.55)]
        cubes_pal = [acc, deep]
    bok_pal = ([acc, acc, _mixrgb(acc, (255, 255, 255), 0.25), light] if dark else palette)   # cerchi più saturi, non grigi
    sharp = Image.new("RGBA", (W, H), (0, 0, 0, 0)); sd = ImageDraw.Draw(sharp)
    bok_s = Image.new("RGBA", (W, H), (0, 0, 0, 0)); bs = ImageDraw.Draw(bok_s)
    bok_b = Image.new("RGBA", (W, H), (0, 0, 0, 0)); bb = ImageDraw.Draw(bok_b)
    haze = Image.new("L", (W, H), 0); hd = ImageDraw.Draw(haze)

    def blocked(x, y, rad):
        r0, r1 = max(0, int(y - rad) // Q), int(y + rad) // Q + 1
        c0, c1 = max(0, int(x - rad) // Q), int(x + rad) // Q + 1
        return grown[r0:r1, c0:c1].any()

    for (p0, p1, p2, p3) in paths:
        wd = rnd.uniform(0.11, 0.19) * W                             # larghezza della strisciata
        sigma = wd / 2.3
        phases = [rnd.uniform(0, 6.28) for _ in range(3)]
        samples = [bez(t, p0, p1, p2, p3) for t in np.linspace(0, 1, 160)]
        length = sum(math.dist(samples[i], samples[i + 1]) for i in range(159))
        hd.line(samples, fill=int(70 * k), width=int(wd * 1.5), joint="curve")
        n = int(length / 1500 * 170 * k)
        for _ in range(n):
            t = min(1.0, max(0.0, rnd.betavariate(1.5, 1.5)))
            dens = 0.55 + 0.45 * math.sin(t * 9 + phases[0]) * math.sin(t * 5 + phases[1])  # grumi più densi e radure
            if rnd.random() > dens:
                continue
            x, y = bez(t, p0, p1, p2, p3)
            xe, ye = bez(min(1, t + 0.01), p0, p1, p2, p3)
            dx, dy = xe - x, ye - y
            nrm = math.hypot(dx, dy) or 1
            off = rnd.gauss(0, sigma)
            x += -dy / nrm * off + rnd.gauss(0, 10); y += dx / nrm * off + rnd.gauss(0, 10)
            if not (8 < x < W - 8 and 8 < y < H - 8):
                continue
            core = max(0.15, 1 - abs(off) / (2.2 * sigma))             # più vivo al centro della strisciata
            roll = rnd.random()
            col = rnd.choice(palette)
            if roll < 0.035:                                           # cubetto quadrato, in mezzo alle particelle
                sz = rnd.choice([6, 8, 10, 13, 17, 22])
                if blocked(x, y, 36):
                    continue
                cc = rnd.choice(cubes_pal)
                sd.rectangle((x, y, x + sz, y + sz), fill=cc + (int(rnd.uniform(90, 200) * (0.5 + core / 2)),))
            elif roll < 0.60:                                          # polvere fine
                rad = rnd.uniform(0.9, 2.0)
                if blocked(x, y, 2):
                    continue
                sd.ellipse((x - rad, y - rad, x + rad, y + rad), fill=col + (int(rnd.uniform(130, 255) * (0.45 + core / 2)),))
            elif roll < 0.82:                                          # scintilla con alone
                rad = rnd.uniform(2.0, 4.2)
                if blocked(x, y, 30):
                    continue
                sd.ellipse((x - rad, y - rad, x + rad, y + rad), fill=col + (int(rnd.uniform(190, 255)),))
            elif roll < 0.92:                                          # bokeh piccolo (cerchio morbido con bordo leggero)
                rad = rnd.uniform(6, 15)
                if blocked(x, y, 2):
                    continue
                a = int(rnd.uniform(35, 95) * k * (0.5 + core / 2))
                bc = rnd.choice(bok_pal)
                bs.ellipse((x - rad, y - rad, x + rad, y + rad), fill=bc + (a,), outline=bc + (min(255, a + 40),), width=1)
            elif roll < 0.985:                                         # bokeh grande, molto sfocato
                rad = rnd.uniform(20, 46)
                if blocked(x, y, 2):
                    continue
                bb.ellipse((x - rad, y - rad, x + rad, y + rad), fill=rnd.choice(bok_pal) + (int(rnd.uniform(22, 55) * k),))
            elif dark:                                                 # lampo a croce
                ln = rnd.uniform(12, 26)
                if blocked(x, y, ln + 30):
                    continue
                cc = col + (230,)
                sd.line((x - ln, y, x + ln, y), fill=cc, width=1)
                sd.line((x, y - ln, x, y + ln), fill=cc, width=1)
                sd.ellipse((x - 2.5, y - 2.5, x + 2.5, y + 2.5), fill=(255, 255, 255, 255))

    # maschera morbida delle zone libere: niente alone su testo, logo e immagini
    fr = ~grown
    for _ in range(8):                                             # altri 32 px a opacità zero attorno al contenuto
        f2 = fr.copy()
        f2[1:, :] &= fr[:-1, :]; f2[:-1, :] &= fr[1:, :]
        f2[:, 1:] &= fr[:, :-1]; f2[:, :-1] &= fr[:, 1:]
        fr = f2
    soft = np.kron(fr.astype(np.uint8) * 255, np.ones((Q, Q), dtype=np.uint8))[:H, :W]
    soft = Image.fromarray(soft).filter(ImageFilter.GaussianBlur(56))      # poi sfuma su ~110 px
    lut = [int(255 * (lambda x: x * x * (3 - 2 * x))(min(1.0, max(0.0, (v - 20) / 215)))) for v in range(256)]
    soft = soft.point(lut)                                                  # smoothstep: nessun bordo netto
    base = img.convert("RGBA")
    haze_col = acc if dark else _mixrgb(acc, (0, 0, 0), 0.3)
    haze = haze.filter(ImageFilter.GaussianBlur(90))
    haze_soft = soft                                               # la nebbia sfuma fino a sparire vicino al testo
    haze = ImageChops.multiply(haze.point(lambda v: int(v * (0.38 if dark else 0.18))), haze_soft)
    layer = Image.new("RGBA", (W, H), haze_col + (0,)); layer.putalpha(haze)
    base = Image.alpha_composite(base, layer)
    for lay, blur in ((bok_b, 7), (bok_s, 2.2)):
        lay = lay.filter(ImageFilter.GaussianBlur(blur))
        lay.putalpha(ImageChops.multiply(lay.getchannel("A"), soft))
        base = Image.alpha_composite(base, lay)
    if dark:                                                       # alone attorno alle particelle vive (luce che sfuma)
        halo = sharp.filter(ImageFilter.GaussianBlur(5))
        halo.putalpha(ImageChops.multiply(halo.getchannel("A").point(lambda v: min(255, int(v * 1.5))), soft))
        base = Image.alpha_composite(base, halo)
    sharp.putalpha(ImageChops.multiply(sharp.getchannel("A"), soft))
    base = Image.alpha_composite(base, sharp)
    img.paste(base.convert("RGB"))
    return img


def cube_texture_v2(img, seed, accent, dark, keep_out=(), density=1.0, glow=None):
    """Cubetti sparsi in modo libero: dimensioni molto varie (da puntini a quadrati grandi), gruppi irregolari di
    1–4 quadratini con leggere variazioni di colore e di posizione, più fitti ai bordi e con qualche cubetto negli
    angoli liberi. Si evitano solo le sovrapposizioni: con testo, logo e immagini già disegnati (letti dai pixel, più i
    rettangoli `keep_out`) e tra cubetti. `density` = quantità (1 = copertine, ~0.3 = slide interne).
    Prima si stendono le strisciate luminose (glow_streaks), che riempiono le zone vuote; i cubetti si mescolano."""
    import random
    import numpy as np
    rnd = random.Random(f"{seed}")
    Q = _Q
    grown = occupancy(img, keep_out)
    if GLOW if glow is None else glow:
        glow_streaks(img, seed, HL if (MONO and HL) else accent, dark, grown=grown, density=density)
    a = tuple(int(accent.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    bases = ([(42, 64, 88, 255), (31, 92, 90, 255), (120, 135, 150, 130), a + (100,)] if dark else
             [(201, 214, 223, 255), (176, 196, 210, 220), a + (115,), (14, 34, 51, 45)])
    if MONO and HL:
        bases = _hl_tints(dark, 255)
    d = ImageDraw.Draw(img, "RGBA")
    taken = grown.copy()

    def tint(col):                                                 # lieve variazione di tinta e trasparenza
        j = rnd.randint(-14, 14)
        return (max(0, min(255, col[0] + j)), max(0, min(255, col[1] + j + rnd.randint(-6, 6))),
                max(0, min(255, col[2] + j)), max(40, min(255, col[3] + rnd.randint(-25, 25))))

    def try_place(x, y):
        s0 = rnd.choice([9, 12, 16, 20, 26, 34, 44]) if density >= 0.6 else rnd.choice([8, 11, 14, 18, 24])
        n = rnd.choice([1, 1, 1, 2, 2, 3, 4])
        cells, gap = [], rnd.randint(2, 5)
        cx, cy = 0, 0
        for _ in range(n):                                         # gruppo irregolare: ogni cubetto ha dimensione propria
            sz = max(7, int(s0 * rnd.uniform(0.55, 1.15)))
            cells.append((cx, cy, sz))
            if rnd.random() < 0.5:
                cx += sz + gap
                cy += rnd.randint(-gap, gap) * 2
            else:
                cy += sz + gap
                cx += rnd.randint(-gap, gap) * 2
        x0 = min(c[0] for c in cells); y0 = min(c[1] for c in cells)
        x1 = max(c[0] + c[2] for c in cells); y1 = max(c[1] + c[2] for c in cells)
        bx0, by0, bx1, by1 = x + x0, y + y0, x + x1, y + y1
        if bx0 < 6 or by0 < 6 or bx1 > W - 6 or by1 > H - 6:
            return False
        r0, r1, c0, c1 = (by0 - 8) // Q, (by1 + 8) // Q, (bx0 - 8) // Q, (bx1 + 8) // Q
        if taken[max(0, r0):r1 + 1, max(0, c0):c1 + 1].any():
            return False
        base = rnd.choice(bases)
        for ox, oy, sz in cells:
            d.rectangle((x + ox, y + oy, x + ox + sz, y + oy + sz), fill=tint(base))
        taken[max(0, r0 - 6):r1 + 7, max(0, c0 - 6):c1 + 7] = True      # respiro di ~24 px attorno a ogni gruppo
        return True

    # 1) qualche cubetto negli angoli liberi
    for (x, y) in [(18, 40), (W - 130, 40), (18, H - 150), (W - 130, H - 150)]:
        if rnd.random() < 0.55 + 0.3 * density:
            for _ in range(14):
                if try_place(x + rnd.randint(0, 100), y + rnd.randint(0, 100)):
                    break
    # 2) riempimento casuale degli spazi liberi, più fitto verso i bordi
    target = int(round(20 * density * (1.5 if density >= 0.6 else 1.4)))
    if GLOW if glow is None else glow:
        target = int(round(target * 0.55))                         # le strisciate portano già cubetti: meno sparsi
    placed = 0
    for _ in range(1500):
        if placed >= target:
            break
        x = rnd.choice([rnd.randint(0, 110), rnd.randint(W - 240, W - 10), rnd.randint(0, W)]) \
            if rnd.random() < 0.7 else rnd.randint(0, W)
        y = rnd.randint(30, H - 30)
        if try_place(x, y):
            placed += 1


def cube_texture(img, seed, accent, dark, keep_out=(), density=1.0, glow=None):
    """Gruppi di 1–4 cubetti sparsi, più fitti ai bordi, mai sopra le zone di testo (`keep_out`: rettangoli)."""
    if CUBE_V2:
        return cube_texture_v2(img, seed, accent, dark, keep_out, density, glow)
    import random
    rnd = random.Random(seed)
    d = ImageDraw.Draw(img, "RGBA")
    a = tuple(int(accent.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    cols = ([(42, 64, 88, 255), (31, 92, 90, 255), (120, 135, 150, 120), a + (95,)] if dark else
            [(201, 214, 223, 255), (176, 196, 210, 200), a + (110,), (14, 34, 51, 40)])
    if MONO and HL:
        cols = _hl_tints(dark, 255)
    placed = 0
    for _ in range(400):
        if placed >= 44:
            break
        s = rnd.choice([8, 12, 16, 22])
        x = rnd.choice([rnd.randint(0, 60), rnd.randint(W - 230, W - 10), rnd.randint(0, W)]) if rnd.random() < 0.8 \
            else rnd.randint(0, W)
        y = rnd.randint(20, H - 20)
        box = (x - 4, y - 4, x + 2 * s + 8, y + 2 * s + 8)
        if any(box[0] < k[2] and box[2] > k[0] and box[1] < k[3] and box[3] > k[1] for k in keep_out):
            continue
        col = rnd.choice(cols)
        for dx, dy in rnd.sample([(0, 0), (1, 0), (0, 1), (1, 1)], rnd.randint(1, 4)):
            d.rectangle((x + dx * (s + 3), y + dy * (s + 3), x + dx * (s + 3) + s, y + dy * (s + 3) + s), fill=col)
        placed += 1


def editorial_title(d, text, highlight, x, y, max_w, max_h, color, accent, start=124, minimum=56):
    """Titolo serif in maiuscole e minuscole (stile Nature/Science); le parole del `highlight` nel colore d'accento."""
    hl = {w.strip(":?.,!;").lower() for w in (highlight or "").split()}
    size = start
    while True:
        f = font("SerifExtraBold", size)
        lines = wrap(d, text, f, max_w)
        if (len(lines) * size * 1.08 <= max_h and all(d.textlength(l, font=f) <= max_w for l in lines)) or size <= minimum:
            break
        size -= 4
    for ln in lines:
        cx = x
        for w in ln.split():
            d.text((cx, y), w, font=f, fill=accent if w.strip(":?.,!;").lower() in hl else color)
            cx += d.textlength(w + " ", font=f)
        y += size * 1.08
    return y


def poster_title(d, text, highlight, x, y, max_w, max_h, color, accent, start=150, minimum=64):
    """Titolo in maiuscolo con Anton; le parole del `highlight` nel colore d'accento. Restituisce la y finale."""
    if EDITORIAL:
        return editorial_title(d, text, highlight, x, y, max_w, max_h, color, accent)
    text = text.upper()
    hl = {w.strip(":?.,!;").upper() for w in (highlight or "").split()}
    size = start
    while True:                        # Anton: le maiuscole occupano da 0,31 a 1,19 del corpo; si misura quello
        f = poster_font(size)
        lines = wrap(d, text, f, max_w)
        height = (len(lines) - 1) * size * 1.04 + size * 0.9
        if (height <= max_h and all(d.textlength(l, font=f) <= max_w for l in lines)) or size <= minimum:
            break
        size -= 4
    lift = int(size * 0.3)             # le maiuscole partono esattamente da y
    for ln in lines:
        cx = x
        for w in ln.split():
            d.text((cx, y - lift), w, font=f, fill=accent if w.strip(":?.,!;") in hl else color)
            cx += d.textlength(w + " ", font=f)
        y += size * 1.04
    return y - size * 1.04 + size * 0.9


def poster_base(post, cfg, total):
    """Fondo, barra d'accento e piè di pagina della copertina poster; restituisce (img, d, dark, ink, accent_ink)."""
    c = cfg["colors"]
    dark = poster_theme(post, cfg) == "dark"
    img, d = (canvas if dark else light_canvas)(cfg, 1, total)
    ink = "#FFFFFF" if dark else c["background"]
    acc = c["accent"] if dark else DARK_ACCENT.get(c["accent"], c["background"])
    return img, d, dark, ink, acc


def poster_logo(img, d, cfg, dark, y=80):
    if dark:
        paste_logo(img, "logo-symbol-light", MARGIN - 10, y, height=120)
        paste_logo(img, "logo-wordmark-light", MARGIN + 122, y + 16, height=88)
        return 120
    return _small_lockup(img, d, cfg, y)


def _small_lockup(img, d, cfg, y):
    paste_logo(img, "logo-symbol", MARGIN - 10, y, height=120)
    paste_logo(img, "logo-wordmark", MARGIN + 122, y + 16, height=88)
    return 120


def poster_pill(d, label, x, y, fill, text, quadrant=None):
    pf = font("Bold", 30)
    if quadrant is not None:               # brand v4: quadratino 2×2 con acceso il quadrante della rubrica
        tw = d.textlength(label, font=pf)
        pw = 22 + 30 + 14 + tw + 28
        d.rounded_rectangle((x, y, x + pw, y + 60), radius=30, fill=fill)
        rgb = lambda h: tuple(int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
        tc, fc = rgb(text), rgb(fill)
        dim = tuple(int(tc[i] * 0.32 + fc[i] * 0.68) for i in range(3))
        for i, (ox, oy) in enumerate(((0, 0), (17, 0), (0, 17), (17, 17))):
            d.rounded_rectangle((x + 22 + ox, y + 15 + oy, x + 22 + ox + 13, y + 15 + oy + 13), radius=2,
                                fill=tc if i == quadrant else dim)
        d.text((x + 22 + 30 + 14, y + 11), label, font=pf, fill=text)
        return pw
    pw = d.textlength(label, font=pf) + 56
    d.rounded_rectangle((x, y, x + pw, y + 60), radius=30, fill=fill)
    d.text((x + 28, y + 11), label, font=pf, fill=text)
    return pw


def main_pill(d, post, default, x, y, fill, text):
    """Etichetta principale della copertina: nel brand v4 il nome della rubrica (linea del post), altrimenti `default`."""
    if BRAND_V4:
        line = post_line(post)
        if line == "grant":                       # bandi: dire subito che sono finanziamenti per la ricerca clinica
            return poster_pill(d, GRANT_KICKER, x, y, fill, text)
        if line in V4_RUBRIC:
            return poster_pill(d, V4_RUBRIC[line][0], x, y, fill, text)
    return poster_pill(d, default, x, y, fill, text)


RUBRIC_STYLE = {   # identità delle rubriche: motivo nella pill della copertina e motto nel piè di pagina
    "Checklist": {"motif": "check", "tagline": "The weekly methods check"},
    "Clinical Insights": {"motif": "lens", "tagline": "One paper, one lesson"},
    "Career Path": {"motif": "steps", "tagline": "Academic roles, decoded"},
    "Before you apply": {"motif": "arrow", "tagline": "Fixes that save a submission"},
}
RUBRIC_FOOT = None       # impostato da render_carousel: motto della rubrica nel piè di pagina delle slide interne


def rubric_motif(d, kind, x, y, col, s=30):
    """Piccolo marchio della rubrica, nel linguaggio dei cubetti del brand."""
    w = 4 if s >= 26 else 3
    if kind == "check":          # casella spuntata
        d.rounded_rectangle((x, y, x + s, y + s), radius=max(4, s // 5), outline=col, width=w)
        d.line((x + s * .22, y + s * .5, x + s * .44, y + s * .72), fill=col, width=w + 1)
        d.line((x + s * .44, y + s * .72, x + s * .84, y + s * .24), fill=col, width=w + 1)
    elif kind == "lens":         # il quadratino dentro il riquadro: la lezione dentro l'articolo
        d.rounded_rectangle((x, y, x + s, y + s), radius=max(4, s // 5), outline=col, width=w)
        u = s / 3
        d.rectangle((x + u, y + u, x + 2 * u, y + 2 * u), fill=col)
    elif kind == "steps":        # scala che sale
        u = (s - 4) / 3
        for i in range(3):
            d.rectangle((x + i * (u + 2), y + s - (i + 1) * u, x + i * (u + 2) + u, y + s), fill=col)
    elif kind == "arrow":        # avanti, ma solo dopo i controlli
        u = s / 3
        d.rectangle((x, y + u, x + u - 3, y + 2 * u), fill=col)
        d.rectangle((x + u, y + u, x + 2 * u - 3, y + 2 * u), fill=col)
        d.polygon([(x + 2 * u, y + u * .35), (x + s + 3, y + s / 2), (x + 2 * u, y + u * 2.65)], fill=col)


def extra_pills(d, post, x, y, bg, ink):
    """Pill aggiuntive dopo quella principale: rubrica (es. CHECKLIST) e avviso idoneità dei bandi
    (es. US-BASED TEAMS ONLY). Fondo del tema e testo in inchiostro, per distinguerle dalla principale."""
    labels = [l for l in (post.get("eligibility_flag"), post.get("rubric"), post.get("area_label")) if l]   # l'avviso ha la precedenza
    if BRAND_V4:                                 # brand v4: una sola etichetta per post, nome e colore della rubrica
        return x                                 # (decisione di Stefano, 5/11); l'avviso d'idoneità dei bandi va nel testo
    pf = font("Bold", 28)
    global PILLS_BOTTOM
    row_y = y
    for label in labels:
        style = RUBRIC_STYLE.get(label)
        text = label.upper() + (f" · Nº {post['rubric_no']}" if style and post.get("rubric_no") else "")
        pw = d.textlength(text, font=pf) + 52 + (44 if style else 0)
        if x + pw > W - MARGIN and BRAND_V4 and y == row_y and MARGIN + pw <= W - MARGIN:
            x, y = MARGIN, y + 76                # brand v4: l'etichetta principale è lunga, si va a capo una volta
        if x + pw > W - MARGIN:                  # niente pill tagliate: quelle che non entrano si saltano
            continue
        col = hlc(not SCIENCE, ink) if (MONO and HL) else ink
        if style:                                # rubrica: pill piena nel colore del tipo, con il suo marchio
            d.rounded_rectangle((x, y + 2, x + pw, y + 58), radius=28, fill=col)
            rubric_motif(d, style["motif"], x + 24, y + 16, bg, s=30)
            d.text((x + 24 + 44, y + 13), text, font=pf, fill=bg)
        else:
            d.rounded_rectangle((x, y + 2, x + pw, y + 58), radius=28, fill=bg, outline=col, width=3)
            d.text((x + 26, y + 13), text, font=pf, fill=col)
        x += pw + 16
        PILLS_BOTTOM = y + 60
    return x


PILLS_BOTTOM = 0         # fondo dell'ultima riga di etichette (brand v4: possono andare su due righe)


def _below_pills(top, default_gap):
    """Inizio del titolo sotto le etichette: come prima, o più in basso se sono andate a capo."""
    return max(top + default_gap, PILLS_BOTTOM + 50) if BRAND_V4 else top + default_gap


def photo_cover(post, cfg, total, pic, img, d, dark, ink, acc):
    """Copertina con foto a tutta larghezza in alto (stile Science): logo su targhetta, etichette a cavallo
    tra foto e titolo, titolo serif sotto."""
    c = cfg["colors"]
    band = 560
    img.paste(ImageOps.fit(pic.convert("RGB"), (W, band), Image.LANCZOS), (0, 14))
    d.rounded_rectangle((MARGIN - 30, 50, MARGIN + 470, 190), radius=24, fill=c["background"])
    paste_logo(img, "logo-symbol-light", MARGIN - 14, 60, height=120)
    paste_logo(img, "logo-wordmark-light", MARGIN + 118, 76, height=88)
    py = band - 28
    global PILLS_BOTTOM
    PILLS_BOTTOM = 0
    pw = main_pill(d, post, post.get("category", "Research methods").upper(), MARGIN, py, *pill_colors(c, dark))
    extra_pills(d, post, MARGIN + pw + 16, py, c["background"] if dark else "#FFFFFF", ink)
    ty = _below_pills(py, 100)
    poster_title(d, post["title"], post.get("title_highlight"), MARGIN, ty, W - 2 * MARGIN,
                 H - 300 - ty, ink, hlc(dark, acc), start=96, minimum=52)
    if total:
        d.text((MARGIN, H - 240), "Swipe  →", font=font("ExtraBold", 46), fill=hlc(dark, acc))
    return img


def poster_cover(post, cfg, total):
    """Copertina poster dei post di metodologia (e speciali)."""
    c = cfg["colors"]
    img, d, dark, ink, acc = poster_base(post, cfg, total)
    pic = images.COVER_CACHE.get(post.get("id")) if EDITORIAL else None
    if pic is not None:                  # stile editoriale: foto grande in alto (regola in render_carousel)
        return photo_cover(post, cfg, total, pic, img, d, dark, ink, acc)
    lh = poster_logo(img, d, cfg, dark)
    top = 80 + lh + 50
    global PILLS_BOTTOM
    PILLS_BOTTOM = 0
    pw = main_pill(d, post, post.get("category", "Research methods").upper(), MARGIN, top, *pill_colors(c, dark))
    extra_pills(d, post, MARGIN + pw + 16, top, c["background"] if dark else "#FFFFFF", ink)
    title_top = _below_pills(top, 110)
    end = poster_title(d, post["title"], post.get("title_highlight"), MARGIN, title_top, W - 2 * MARGIN,
                       H - 300 - title_top, ink, acc)
    cube_texture(img, post.get("id") or post["title"], c["accent"], dark,
                 keep_out=[(MARGIN - 20, 60, W - MARGIN + 20, end + 30), (MARGIN - 20, H - 260, 520, H - 60)])
    if total:
        d.text((MARGIN, H - 240), "Swipe  →", font=font("ExtraBold", 46), fill=hlc(dark, acc))
    return img


def poster_grant_cover(post, cfg, total, picture=None):
    """Copertina poster dei bandi: «OPEN CALL», ente, gancio in maiuscolo, scadenza; con foto pertinente in alto."""
    c = cfg["colors"]
    img, d, dark, ink, acc = poster_base(post, cfg, total)
    keep = [(MARGIN - 20, H - 260, 520, H - 60)]
    if picture is not None:
        band = 470
        img.paste(ImageOps.fit(picture.convert("RGB"), (W, band), Image.LANCZOS), (0, 14))
        pw = main_pill(d, post, GRANT_KICKER, MARGIN, band - 30, *pill_colors(c, dark))
        extra_pills(d, post, MARGIN + pw + 16, band - 30, c["background"] if dark else "#FFFFFF", ink)
        y = band + 60
        keep.append((0, 0, W, band + 40))
    else:
        lh = poster_logo(img, d, cfg, dark)
        y = 80 + lh + 50
        pw = main_pill(d, post, GRANT_KICKER, MARGIN, y, *pill_colors(c, dark))
        extra_pills(d, post, MARGIN + pw + 16, y, c["background"] if dark else "#FFFFFF", ink)
        keep.append((MARGIN - 20, y - 10, W - MARGIN + 20, y + 70))
        y += 100
    if post.get("funder"):
        ff, fl, fs = fit(d, post["funder"], "SemiBold", 34, 26, W - 2 * MARGIN, 84, 1.25)
        keep.append((MARGIN - 20, y - 10, W - MARGIN + 20, y + len(fl) * fs * 1.25 + 10))
        y = draw_lines(d, fl, ff, fs, MARGIN, y, c["muted_text"] if dark else INK_MUTED, 1.25) + 16
    if BRAND_V4 and post.get("eligibility_flag"):   # avviso d'idoneità come riga di testo, non come seconda etichetta
        ef = font("Bold", 30)
        d.text((MARGIN, y), post["eligibility_flag"].upper(), font=ef, fill=hlc(dark, acc))
        keep.append((MARGIN - 20, y - 10, W - MARGIN + 20, y + 44))
        y += 56
    box_top, box_h = H - 420, 150
    end = poster_title(d, post["title"], post.get("title_highlight"), MARGIN, y, W - 2 * MARGIN, box_top - y - 30,
                       ink, acc, start=130 if picture is None else 104, minimum=56)
    keep.append((MARGIN - 20, y - 20, W - MARGIN + 20, end + 20))
    if post.get("deadline"):
        d.rounded_rectangle((MARGIN, box_top, W - MARGIN, box_top + box_h), radius=26,
                            fill=(HL if (BRAND_V4 and HL) else c["accent"]) if dark else c["background"])
        lab = c["background"] if dark else c["accent"]
        d.text((MARGIN + 44, box_top + 22), "DEADLINE", font=font("Bold", 28), fill=lab)
        d.text((MARGIN + 44, box_top + 58), post["deadline"] if EDITORIAL else post["deadline"].upper(),
               font=font("SerifExtraBold", 62) if EDITORIAL else poster_font(70),
               fill=c["background"] if dark else "#FFFFFF")
        keep.append((MARGIN - 20, box_top - 20, W - MARGIN + 20, box_top + box_h + 20))
    cube_texture(img, post.get("id") or post["title"], c["accent"], dark, keep_out=keep)
    if total:
        d.text((MARGIN, H - 205), "Swipe  →", font=font("Bold", 40), fill=hlc(dark, acc))
    return img


def poster_positions_cover(post, cfg, total):
    """Copertina poster della raccolta settimanale di posizioni accademiche."""
    c = cfg["colors"]
    img, d, dark, ink, acc = poster_base(post, cfg, total)
    lh = poster_logo(img, d, cfg, dark)
    y = 80 + lh + 50
    n = len(post.get("jobs", []))
    if BRAND_V4:                                  # v4: il nome della rubrica è già il titolo: niente pill che lo ripete,
        sub = f"Week of {post.get('week', '')} · {n} open position{'s' if n != 1 else ''}"   # la settimana sale
        y -= 86
    else:
        pw = poster_pill(d, f"WEEK OF {post.get('week', '')}".upper(), MARGIN, y, *pill_colors(c, dark))
        extra_pills(d, post, MARGIN + pw + 16, y, c["background"] if dark else "#FFFFFF", ink)
        sub = f"{n} open position{'s' if n != 1 else ''} this week"
    d.text((MARGIN, y + 86), sub, font=font("SemiBold", 36),
           fill=c["muted_text"] if dark else INK_MUTED)
    t_top = y + 160
    end = poster_title(d, post["title"], post.get("title_highlight"), MARGIN, t_top, W - 2 * MARGIN, 470, ink, acc)
    counts = {}
    for j in post.get("jobs", []):
        t = SHORT_TYPE.get(j["type"], j["type"])
        counts[t] = counts.get(t, 0) + 1
    chip_f = font("Bold", 32)
    rows_, row, width = [], [], 0
    for chip in [f"{n} {t}" for t, n in counts.items()]:
        cw = d.textlength(chip, font=chip_f) + 44
        if row and width + cw > W - 2 * MARGIN:
            rows_.append(row)
            row, width = [], 0
        row.append((chip, cw))
        width += cw + 16
    if row:
        rows_.append(row)
    cy = H - 270 - 76 * len(rows_)
    keep = [(MARGIN - 20, 60, W - MARGIN + 20, end + 30), (MARGIN - 20, cy - 20, W - MARGIN + 20, H - 60)]
    for row in rows_:
        x = MARGIN
        for chip, cw in row:
            chip_c = hlc(dark, ink) if (MONO and HL) else ink
            d.rounded_rectangle((x, cy, x + cw, cy + 60), radius=30, outline=chip_c, width=3)
            d.text((x + 22, cy + 11), chip, font=chip_f, fill=chip_c)
            x += cw + 16
        cy += 76
    cube_texture(img, post.get("id") or post["title"], c["accent"], dark, keep_out=keep)
    if total:
        d.text((MARGIN, H - 220), "Swipe  →", font=font("Bold", 40), fill=hlc(dark, acc))
    return img


def cover(post, cfg, total):
    """Copertina in negativo: fondo chiaro, logo, etichetta del tema, titolo con evidenziatore."""
    if cfg.get("cover_style") == "poster":
        return poster_cover(post, cfg, total)
    c = cfg["colors"]
    navy = c["background"]
    img, d = light_canvas(cfg, 1, total)
    logo_h = logo_lockup(img, d, MARGIN - 10, 80, cfg)
    pill_top = 80 + logo_h + 50
    pill_f = font("Bold", 30)
    label = post.get("category", "Research methods").upper()
    pw = d.textlength(label, font=pill_f) + 56
    d.rounded_rectangle((MARGIN, pill_top, MARGIN + pw, pill_top + 60), radius=30, outline=navy, width=3)
    d.text((MARGIN + 28, pill_top + 11), label, font=pill_f, fill=navy)
    extra_pills(d, post, MARGIN + pw + 16, pill_top, "#FFFFFF", navy)
    title_top = pill_top + 110
    fnt, lines, size = fit(d, post["title"], H_("ExtraBold"), 124, 64, W - 2 * MARGIN, H - 320 - title_top, 1.08)
    phrase = post.get("title_highlight") or (lines[-1] if lines else "")
    draw_rich(d, post["title"], phrase, fnt, size, MARGIN, title_top, W - 2 * MARGIN, navy, 1.08, HLC(c), half=True)
    if total:
        d.text((MARGIN, H - 240), "Swipe  →", font=font("ExtraBold", 46), fill=hlc(False, DARK_ACCENT.get(c["accent"], navy)))
    return img


def grant_cover(post, cfg, total):
    """Copertina dei bandi in negativo: «OPEN CALL», ente, titolo evidenziato e scadenza. Con una foto Pixabay
    scelta per il bando (images.cover_photo) la foto occupa la fascia alta e il testo si compatta sotto."""
    import images
    picture = images.COVER_CACHE.get(post.get("id")) if cfg.get("grant_cover_photo") else None
    if cfg.get("cover_style") == "poster":
        return poster_grant_cover(post, cfg, total, picture)
    c = cfg["colors"]
    navy = c["background"]
    img, d = light_canvas(cfg, 1, total)
    badge_f = font("ExtraBold", 36)
    bw = d.textlength("OPEN CALL", font=badge_f) + 64
    if picture is not None:
        band = 500
        pic = ImageOps.fit(picture.convert("RGB"), (W, band), Image.LANCZOS)
        img.paste(pic, (0, 14))                                          # sotto la riga d'accento in alto
        d.rounded_rectangle((MARGIN, band - 36, MARGIN + bw, band + 34), radius=35, fill=c["accent"])
        d.text((MARGIN + 32, band - 24), "OPEN CALL", font=badge_f, fill=navy)
        extra_pills(d, post, MARGIN + bw + 16, band - 33, "#FFFFFF", navy)
        y = band + 70
        box_top, box_h = H - 400, 160
    else:
        d.rounded_rectangle((MARGIN, 150, MARGIN + bw, 220), radius=35, fill=c["accent"])
        d.text((MARGIN + 32, 162), "OPEN CALL", font=badge_f, fill=navy)
        extra_pills(d, post, MARGIN + bw + 16, 153, "#FFFFFF", navy)
        paste_logo(img, "logo-symbol", W - MARGIN - 120, 120, height=120)
        y = 260
        box_top, box_h = H - 470, 190
    if post.get("funder"):
        ff, fl, fs = fit(d, post["funder"], "SemiBold", 38 if picture is None else 32, 26, W - 2 * MARGIN, 90, 1.25)
        y = draw_lines(d, fl, ff, fs, MARGIN, y, INK_MUTED, 1.25) + (30 if picture is None else 18)
    fnt, lines, size = fit(d, post["title"], H_("ExtraBold"), 88 if picture is None else 72, 44, W - 2 * MARGIN,
                           box_top - y - (60 if picture is None else 36), 1.15)
    phrase = post.get("title_highlight") or (lines[-1] if lines else "")
    draw_rich(d, post["title"], phrase, fnt, size, MARGIN, y, W - 2 * MARGIN, navy, 1.15, HLC(c), half=True)
    if post.get("deadline"):
        d.rounded_rectangle((MARGIN, box_top, W - MARGIN, box_top + box_h), radius=28, fill=navy)
        d.text((MARGIN + 50, box_top + 26), "DEADLINE", font=font("Bold", 30), fill=c["accent"])
        d.text((MARGIN + 50, box_top + (72 if picture is not None else 80)), post["deadline"],
               font=font("ExtraBold", 64 if picture is not None else 70), fill="#FFFFFF")
    if total:
        d.text((MARGIN, H - 220 if picture is None else H - 205), "Swipe  →", font=font("Bold", 40), fill=navy)
    return img


def content(slide, number, cfg, index, total):
    c = cfg["colors"]
    img, d = canvas(cfg, index, total)
    hf, hl, hs = fit(d, slide["heading"], H_("ExtraBold"), 76, 46, W - 2 * MARGIN, 300, 1.15)
    head_h = len(hl) * hs * 1.15
    bf, bl, bs = fit(d, slide["body"], "Regular", 54, 32, W - 2 * MARGIN, H - 170 - 180 - head_h - 220, 1.4)
    block = 180 + head_h + 40 + len(bl) * bs * 1.45
    top = max(150, (H - block) / 2 - 50)   # blocco centrato in verticale
    d.text((MARGIN, top), f"{number:02d}", font=font(H_("ExtraBold"), 120), fill=HLT(not SCIENCE, c["accent"]))
    y = draw_lines(d, hl, hf, hs, MARGIN, top + 180, HLT(not SCIENCE, c["text"]) or c["text"], 1.15) + 44
    draw_rich(d, slide["body"], slide.get("highlight"), bf, bs, MARGIN, y, W - 2 * MARGIN,
              c["muted_text"], 1.4, HLC(c), c["background"])
    source_line(d, slide, cfg)
    return img


def _rounded(picture, w, h, radius):
    """Ritaglia l'immagine a w×h e ne arrotonda gli angoli."""
    pic = ImageOps.fit(picture, (w, h), Image.LANCZOS)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
    return pic, mask


def illustrated(slide, number, cfg, index, total, picture):
    """Slide con testo e immagine: numero e titolo in alto, illustrazione al centro, spiegazione sotto."""
    c = cfg["colors"]
    img, d = canvas(cfg, index, total)
    text_w = W - 2 * MARGIN
    top, bottom = 90, H - (190 if slide.get("source") else 150)   # spazio utile sopra il piè di pagina

    d.text((MARGIN, top), f"{number:02d}", font=font(H_("ExtraBold"), 72), fill=HLT(not SCIENCE, c["accent"]))
    hf, hl, hs = fit(d, slide["heading"], H_("Bold"), 54, 38, text_w, 140, 1.2)
    y = draw_lines(d, hl, hf, hs, MARGIN, top + 100, HLT(not SCIENCE, c["text"]) or c["text"], 1.2) + 30

    # il testo ha la precedenza e deve restare leggibile sul telefono: corpo più grande,
    # l'immagine occupa lo spazio che resta (tra 340 e 520 px di altezza)
    bf, bl, bs = fit(d, slide["body"], "Regular", 48, 34, text_w, bottom - y - 340 - 70, 1.4)
    body_h = len(bl) * bs * 1.4
    pic_h = int(max(340, min(520, bottom - y - 70 - body_h)))

    if callable(picture):                      # schema o figura disegnati alla misura esatta (visuals.py): mai tagliati
        drawn = picture(text_w, pic_h)
        if drawn is None:
            return content(slide, number, cfg, index, total)
        mask = Image.new("L", (text_w, pic_h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, text_w - 1, pic_h - 1), radius=28, fill=255)
        pic = drawn.resize((text_w, pic_h)) if drawn.size != (text_w, pic_h) else drawn
    else:
        pic, mask = _rounded(picture, text_w, pic_h, 28)
    img.paste(pic, (MARGIN, int(y)), mask)
    d.rounded_rectangle((MARGIN, int(y), W - MARGIN, int(y) + pic_h), radius=28, outline=c["accent"], width=3)

    draw_rich(d, slide["body"], slide.get("highlight"), bf, bs, MARGIN, y + pic_h + 40, text_w,
              c["muted_text"], 1.4, HLC(c), c["background"])
    source_line(d, slide, cfg)
    return img


def numbers_slide(post, cfg, index, total):
    """Post speciali: i numeri raggiunti, grandi e in colore d'accento, con la loro etichetta."""
    c = cfg["colors"]
    img, d = canvas(cfg, index, total)
    d.text((MARGIN, 150), post.get("numbers_label", "By the numbers").upper(), font=font("Bold", 34), fill=HLT(not SCIENCE, c["accent"]))
    rows = post["numbers"]
    top, bottom = 240, H - 200
    step_h = (bottom - top) / len(rows)
    num_f = font("ExtraBold", min(120, int(step_h * .62)))
    col = max(d.textlength(str(n), font=num_f) for n, _ in rows) + 40
    for i, (num, label) in enumerate(rows):
        y = top + i * step_h
        d.text((MARGIN, y), str(num), font=num_f, fill=HLT(not SCIENCE, c["accent"]))
        lf, ll, ls = fit(d, label, "SemiBold", 40, 28, W - 2 * MARGIN - col, step_h - 30, 1.25)
        block = len(ll) * ls * 1.25
        ny = y + (num_f.size * 1.0 - block) / 2 + 6
        draw_lines(d, ll, lf, ls, MARGIN + col, ny, c["text"], 1.25)
        if i < len(rows) - 1:
            d.line((MARGIN, y + step_h - 14, W - MARGIN, y + step_h - 14), fill=_ld(), width=2)
    return img


def key_phrase(text):
    """Parola chiave da evidenziare in una voce breve (senza AI): un numero con la sua unità, altrimenti la prima
    proposizione (fino alla prima virgola o ai due punti, al massimo 6 parole)."""
    import re
    m = re.search(r"\d[\d–\-]*\s*[A-Za-z]+(?:\s+(?:weeks|years|days|months))?", text)
    if m:
        return m.group(0).strip(" .,")
    head = re.split(r"[,:;.]", text, 1)[0].split()
    return " ".join(head[:6])


def facts_slide(post, cfg, index, total):
    """Slide dei dati chiave (bandi): etichetta in turchese, valore in bianco, una voce sotto l'altra."""
    c = cfg["colors"]
    img, d = canvas(cfg, index, total)
    d.text((MARGIN, 150), post.get("facts_label", "KEY FACTS").upper(), font=font("Bold", 34), fill=HLT(not SCIENCE, c["accent"]))
    facts = post["facts"]
    text_w = W - 2 * MARGIN
    space = H - 150 - 260          # tra il titolo e il piè di pagina
    for size in range(42, 27, -2):
        label_f, value_f = font("SemiBold", max(22, size - 14)), font("SemiBold", size)
        blocks = [(k, wrap(d, v, value_f, text_w)) for k, v in facts]
        need = sum(size - 14 + 14 + len(ls) * size * 1.3 + 34 for _, ls in blocks)
        if need <= space:
            break
    y = 240
    for k, lines in blocks:
        d.text((MARGIN, y), k.upper(), font=label_f, fill=c["muted"])
        y += size - 14 + 14
        if MONO and HL:
            ph = key_phrase(" ".join(lines))
            y = draw_rich(d, " ".join(lines), ph, value_f, size, MARGIN, y, text_w, c["text"], 1.3, HLC(c), c["background"]) + 34
        else:
            y = draw_lines(d, lines, value_f, size, MARGIN, y, c["text"], 1.3) + 34
    return img


def _bookmark(d, x, y, c, s=46):
    d.polygon([(x, y), (x + s * .7, y), (x + s * .7, y + s), (x + s * .35, y + s * .72), (x, y + s)], outline=c, width=5)


def _plane(d, x, y, c, s=48):
    d.polygon([(x, y + s * .45), (x + s, y), (x + s * .62, y + s), (x + s * .45, y + s * .58)], outline=c, width=5)
    d.line([(x + s * .45, y + s * .58), (x + s, y)], fill=c, width=5)


def _person_plus(d, x, y, c, s=48):
    d.ellipse((x + s * .12, y, x + s * .52, y + s * .4), outline=c, width=5)
    d.arc((x - s * .05, y + s * .45, x + s * .7, y + s * 1.15), 180, 360, fill=c, width=5)
    d.line([(x + s * .78, y + s * .3), (x + s * 1.1, y + s * .3)], fill=c, width=5)
    d.line([(x + s * .94, y + s * .14), (x + s * .94, y + s * .46)], fill=c, width=5)


def _instagram_glyph(d, x, y, c, s=44):
    d.rounded_rectangle((x, y, x + s, y + s), radius=int(s * .28), outline=c, width=4)
    d.ellipse((x + s * .27, y + s * .27, x + s * .73, y + s * .73), outline=c, width=4)
    d.ellipse((x + s * .72, y + s * .16, x + s * .84, y + s * .28), fill=c)


def _facebook_glyph(d, x, y, c, bg, s=44):
    d.ellipse((x, y, x + s, y + s), fill=c)
    f = font("ExtraBold", int(s * .78))
    d.text((x + s * .5 - d.textlength("f", font=f) / 2 + 2, y + s * .2), "f", font=f, fill=bg)


def _bluesky_glyph(d, x, y, c, s=44):
    """Farfalla/fiocco Bluesky disegnata come poligono stilizzato."""
    cx, cy = x + s / 2, y + s / 2
    # ala sinistra superiore
    d.polygon([(cx, cy), (x + s * .1, y + s * .15), (x + s * .42, y + s * .42)], fill=c)
    # ala destra superiore
    d.polygon([(cx, cy), (x + s * .9, y + s * .15), (x + s * .58, y + s * .42)], fill=c)
    # ala sinistra inferiore
    d.polygon([(cx, cy), (x + s * .05, y + s * .72), (x + s * .42, y + s * .58)], fill=c)
    # ala destra inferiore
    d.polygon([(cx, cy), (x + s * .95, y + s * .72), (x + s * .58, y + s * .58)], fill=c)


def closing(post, cfg, total):
    """Chiusura in negativo: messaggio da ricordare evidenziato, scheda profilo con Follow / Save / Share."""
    c = cfg["colors"]
    navy = c["background"]
    img, d = light_canvas(cfg, total, total)
    if post.get("takeaway") and post.get("kind") not in ("grant", "positions"):   # Funding calls (5/11) e Academic positions (8/11): niente key takeaway
        d.text((MARGIN, 170), "KEY TAKEAWAY", font=font("Bold", 34), fill=hlc(False, DARK_ACCENT.get(c["accent"], navy)))
        card_top = H - 660
        fnt, lines, size = fit(d, post["takeaway"], H_("ExtraBold"), 72, 44, W - 2 * MARGIN, card_top - 240 - 50, 1.2)
        draw_rich(d, post["takeaway"], post.get("takeaway_highlight"), fnt, size, MARGIN, 240, W - 2 * MARGIN,
                  navy, 1.2, HLC(c), half=True)
    else:                                         # solo la scheda profilo, centrata
        card_top = (H - 500) // 2
    d.rounded_rectangle((MARGIN, card_top, W - MARGIN, card_top + 500), radius=32, fill=navy)
    sym = paste_logo(img, "logo-symbol-light", MARGIN + 30, card_top + 22, height=140)
    if sym:
        wx = MARGIN + 30 + sym[0] + 18
        paste_logo(img, "logo-wordmark-light", wx, card_top + 30, height=100)
    else:
        logo_mark(img, d, MARGIN + 50, card_top + 46, 90, c["accent"], navy, cfg)
        d.text((MARGIN + 165, card_top + 52), cfg["brand_name"], font=font("Bold", 38), fill="#FFFFFF")
        d.text((MARGIN + 165, card_top + 102), cfg.get("tagline", "Methodology made practical"),
               font=font("Regular", 30), fill=c["muted_text"])
    x, ay = MARGIN + 50, card_top + 200
    for icon, label in ((_person_plus, "Follow"), (_bookmark, "Save"), (_plane, "Share")):
        icon(d, x, ay, c["accent"])
        d.text((x, ay + 74), label, font=font("SemiBold", 30), fill="#FFFFFF")
        x += 270
    cta1, cta2 = post.get("closing_cta") or ("Save it for your next protocol", None)
    cta = cta1 + (f" · {cta2}" if cta2 else "")
    cf, cl, cs = fit(d, cta, "Regular", 28, 22, W - 2 * MARGIN - 100, 40, 1.2)
    d.text((MARGIN + 50, card_top + 345), cl[0], font=cf, fill=c["muted_text"])
    # dove trovarci: Instagram e Facebook con lo stesso nome
    d.line((MARGIN + 50, card_top + 400, W - MARGIN - 50, card_top + 400), fill=_ld(), width=2)
    sy = card_top + 425
    x = MARGIN + 50
    # icone ufficiali (Simple Icons, CC0) dei profili attivi: Bluesky e Threads solo se configurati
    nets = post.get("networks") or (["instagram", "facebook"] + [n for n in ("bluesky", "threads") if cfg.get(f"{n}_handle")] + ["linkedin"])
    for n in nets:
        size = paste_logo(img, f"icon-{n}", x, sy, height=44)
        if size is None:                       # icone mancanti: disegno semplificato di riserva
            (_instagram_glyph(d, x, sy, "#FFFFFF") if n == "instagram" else _facebook_glyph(d, x, sy, "#FFFFFF", navy))
        x += 66
    d.text((x + 6, sy + 4), cfg["handle"], font=font("SemiBold", 32), fill="#FFFFFF")
    if post.get("kind") in ("grant", "positions"):      # bandi e posizioni: il sito con tutte le schede (9/11)
        site = (cfg.get("links_page_url") or "https://clinicalresearchchaos.com").split("://")[-1].strip("/")
        what = "ALL OPEN CALLS" if post["kind"] == "grant" else "ALL OPEN POSITIONS"
        y0 = card_top + 500 + 56
        d.text((MARGIN, y0), what, font=font("Bold", 30), fill=hlc(False, DARK_ACCENT.get(c["accent"], navy)))
        sf, sl, ss = fit(d, site, H_("ExtraBold"), 64, 40, W - 2 * MARGIN, 90, 1.1)
        draw_lines(d, sl, sf, ss, MARGIN, y0 + 48, navy, 1.1)
    return img


SHORT_TYPE = {"Clinical academic & fellowship": "Clinical fellowship", "Research assistant / associate": "Research staff"}


def positions_cover(post, cfg, total):
    """Copertina della raccolta settimanale di posizioni accademiche (in negativo, accento proprio)."""
    if cfg.get("cover_style") == "poster":
        return poster_positions_cover(post, cfg, total)
    c = cfg["colors"]
    navy = c["background"]
    img, d = light_canvas(cfg, 1, total)
    logo_lockup(img, d, MARGIN - 10, 80, cfg)
    badge_f = font("ExtraBold", 34)
    label = "ACADEMIC POSITIONS FOR CLINICAL RESEARCHERS"
    bw = d.textlength(label, font=badge_f) + 60
    d.rounded_rectangle((MARGIN, 300, MARGIN + bw, 366), radius=33, fill=c["accent"])
    d.text((MARGIN + 30, 312), label, font=badge_f, fill=navy)
    extra_pills(d, post, MARGIN + bw + 16, 303, "#FFFFFF", navy)
    d.text((MARGIN, 396), f"Week of {post.get('week', '')}", font=font("SemiBold", 36), fill=INK_MUTED)
    fnt, lines, size = fit(d, post["title"], H_("ExtraBold"), 100, 60, W - 2 * MARGIN, 420, 1.12)
    draw_rich(d, post["title"], post.get("title_highlight"), fnt, size, MARGIN, 470, W - 2 * MARGIN, navy, 1.12,
              HLC(c), half=True)
    counts = {}
    for j in post.get("jobs", []):
        t = SHORT_TYPE.get(j["type"], j["type"])
        counts[t] = counts.get(t, 0) + 1
    chip_f = font("Bold", 32)
    chips = [f"{n} {t}" for t, n in counts.items()]
    rows_, row, width = [], [], 0                 # i chip vanno a capo invece di uscire dalla slide
    for chip in chips:
        cw = d.textlength(chip, font=chip_f) + 44
        if row and width + cw > W - 2 * MARGIN:
            rows_.append(row)
            row, width = [], 0
        row.append((chip, cw))
        width += cw + 16
    if row:
        rows_.append(row)
    y = H - 270 - 76 * len(rows_)
    for row in rows_:
        x = MARGIN
        for chip, cw in row:
            d.rounded_rectangle((x, y, x + cw, y + 60), radius=30, outline=navy, width=3)
            d.text((x + 22, y + 11), chip, font=chip_f, fill=navy)
            x += cw + 16
        y += 76
    if total:
        d.text((MARGIN, H - 220), "Swipe  →", font=font("Bold", 40), fill=navy)
    return img


def position_slide(job, number, cfg, index, total):
    """Una posizione per slide, a scheda: titolo, poi università, tipo, tema, SSD, durata, sede e scadenza
    (le righe senza dato non compaiono)."""
    c = cfg["colors"]
    img, d = canvas(cfg, index, total)
    tf = font("ExtraBold", 32)
    tw = d.textlength(job["type"].upper(), font=tf) + 48
    pf_, pt_ = pill_colors(c, True)
    d.rounded_rectangle((MARGIN, 130, MARGIN + tw, 190), radius=30, fill=pf_)
    d.text((MARGIN + 24, 141), job["type"].upper(), font=tf, fill=pt_)
    d.text((W - MARGIN - d.textlength(f"{number:02d}", font=font("ExtraBold", 72)), 118), f"{number:02d}",
           font=font("ExtraBold", 72), fill=HLT(True, c["accent"]))
    hf, hl, hs = fit(d, job["title"], H_("Bold"), 54, 36, W - 2 * MARGIN, 200, 1.16)
    y = draw_lines(d, hl, hf, hs, MARGIN, 236, c["text"], 1.16) + 40            # titolo bianco
    rows_ = [("University", job.get("institution")), ("Position", job.get("type")),
             ("Topic", job.get("topic") or job.get("area_label")), ("SSD", job.get("ssd")),
             ("Duration", job.get("duration")), ("Location", job.get("place")), ("Deadline", job.get("deadline"))]
    rows_ = [(k, v) for k, v in rows_ if v]
    label_w = 250
    room = H - 170 - y
    gap = min(150, room / max(1, len(rows_)))
    for k, v in rows_:
        d.line((MARGIN, y, W - MARGIN, y), fill=_ld(), width=2)
        d.text((MARGIN, y + 20), k.upper(), font=font("Bold", 26), fill=HLT(not SCIENCE, c["accent"]))
        last = k == "Deadline"
        vf, vl, vs = fit(d, v, "ExtraBold" if last else "SemiBold", 40 if last else 36, 26, W - 2 * MARGIN - label_w,
                         gap - 28, 1.2)
        draw_lines(d, vl, vf, vs, MARGIN + label_w, y + 14,
                   c["text"], 1.2)                                  # valori bianchi: solo l'etichetta (prima colonna) è a colore
        y += gap
    return img


def _question(post):
    """La domanda finale della didascalia (per la slide «Comment»), se c'è."""
    import re as _re
    qs = _re.findall(r"[^.!?\n]*\?", post.get("caption") or "")
    q = qs[-1].strip() if qs else ""
    return q if 10 <= len(q) <= 140 else "What is your experience? Tell us in the comments."


def source_slide(post, cfg, index, total, meta, thumb=None):
    """Slide «fonte»: l'articolo da cui nasce il post. Con licenza Creative Commons mostra la parte alta della prima
    pagina (rivista, titolo, autori, abstract) su un foglio bianco, con rivista, anno, DOI e licenza sotto;
    altrimenti solo la citazione (titolo, autori, rivista, anno, DOI)."""
    c = cfg["colors"]
    img, d = canvas(cfg, index, total)
    d.text((MARGIN, 150), "BASED ON", font=font("Bold", 34), fill=HLT(not SCIENCE, c["accent"]))
    if thumb is not None:
        box_w, box_h = W - 2 * MARGIN, 760
        page = ImageOps.contain(thumb.convert("RGB"), (box_w - 40, box_h - 40), Image.LANCZOS)
        top = 220
        sheet_h = page.height + 40
        d.rounded_rectangle((MARGIN, top, W - MARGIN, top + sheet_h), radius=18, fill="#FFFFFF")
        img.paste(page, (MARGIN + (box_w - page.width) // 2, top + 20))
        y = top + sheet_h + 44
        rows = [(" · ".join(str(x) for x in (meta.get("journal"), meta.get("year")) if x), "SemiBold", 36, c["accent"]),
                (f"doi.org/{meta['doi']}" if meta.get("doi") else "", "Regular", 30, c["muted_text"]),
                (f"Open access · {meta['license_label']}" if meta.get("license_label") else "", "Regular", 28, c["muted_text"])]
    elif meta.get("harvard"):                 # Latest Science: titolo dell'articolo e reference in stile Harvard
        y = 330
        if meta.get("title"):
            tf, tl, ts = fit(d, meta["title"], H_("Bold"), 56, 32, W - 2 * MARGIN, 440, 1.2)
            y = draw_lines(d, tl, tf, ts, MARGIN, y, c["text"], 1.2) + 40
        rows = [(meta["harvard"], "Regular", 32, c["muted_text"])]
    else:
        y = 400                                   # solo citazione: blocco centrato in verticale
        tf, tl, ts = fit(d, meta["title"], H_("Bold"), 52, 30, W - 2 * MARGIN, 420, 1.2)
        y = draw_lines(d, tl, tf, ts, MARGIN, y, c["text"], 1.2) + 24
        rows = [(meta.get("authors", ""), "SemiBold", 34, c["muted_text"]),
                (" · ".join(str(x) for x in (meta.get("journal"), meta.get("year")) if x), "SemiBold", 34, c["accent"]),
                (f"doi.org/{meta['doi']}" if meta.get("doi") else "", "Regular", 30, c["muted_text"])]
    for txt, weight, size, col in rows:
        if txt:
            lf, ll, ls = fit(d, txt, weight, size, 22, W - 2 * MARGIN, 330 if txt == meta.get("harvard") else 90, 1.25)
            y = draw_lines(d, ll, lf, ls, MARGIN, y, col, 1.25) + 12
    return img


def rule_slide(post, cfg, index, total, with_cta=False):
    """Carosello v2: il messaggio da ricordare su fondo chiaro; con `with_cta` anche salva / commenta / condividi
    in basso, così regola e invito all'azione stanno in una sola slide (carosello più breve)."""
    c = cfg["colors"]
    navy = c["background"]
    img, d = light_canvas(cfg, index, total)
    d.text((MARGIN, 170), post.get("takeaway_label") or "KEY TAKEAWAY", font=font("Bold", 36), fill=hlc(False, DARK_ACCENT.get(c["accent"], navy)))
    room = H - 300 - (250 if not with_cta else 560)
    fnt, lines, size = fit(d, post["takeaway"], H_("ExtraBold"), 100 if not with_cta else 88, 52, W - 2 * MARGIN, room, 1.12)
    draw_rich(d, post["takeaway"], post.get("takeaway_highlight"), fnt, size, MARGIN, 260, W - 2 * MARGIN,
              navy, 1.12, HLC(c), half=True)
    if with_cta:
        y = H - 560
        d.line((MARGIN, y, W - MARGIN, y), fill=_ll(), width=3)
        qf, ql, qs = fit(d, _question(post), "SemiBold", 40, 30, W - 2 * MARGIN, 110, 1.25)
        draw_lines(d, ql, qf, qs, MARGIN, y + 36, navy, 1.25)
        y += 190
        x = MARGIN
        for icon, label in ((_bookmark, "Save"), (_person_plus, "Comment"), (_plane, "Share")):
            icon(d, x, y + 4, navy, s=46)
            d.text((x + 66, y), label, font=font("Bold", 40), fill=navy)
            x += 66 + d.textlength(label, font=font("Bold", 40)) + 50
        d.text((MARGIN, y + 90), f"More: link in bio · {cfg['handle']}", font=font("SemiBold", 34), fill=INK_MUTED)
    return img


def cta_slide(post, cfg, index, total):
    """Carosello v2: call to action esplicita (salva, commenta, condividi) e dove trovarci."""
    c = cfg["colors"]
    img, d = canvas(cfg, index, total)
    d.text((MARGIN, 170), "BEFORE YOU GO", font=font("Bold", 36), fill=HLT(not SCIENCE, c["accent"]))
    import re as _re
    save_line = _re.sub(r"^save (it|this)( post)?\s*", "", ((post.get("closing_cta") or ("",))[0] or ""), flags=_re.I).strip()
    save_line = save_line if len(save_line) > 6 else "for your next protocol"
    if post.get("cta_text"):                       # formato a 7 pagine: invito della rubrica + salva / condividi
        cf, cl, cs = fit(d, post["cta_text"], H_("ExtraBold"), 62, 44, W - 2 * MARGIN, 330, 1.15)
        yy0 = draw_lines(d, cl, cf, cs, MARGIN, 250, "#FFFFFF", 1.15)
        rows = ((_bookmark, "Save this post", save_line), (_plane, "Share it", "with a colleague who needs it"))
        y = max(int(yy0) + 40, 560)
    else:
        rows = ((_bookmark, "Save this post", save_line), (_person_plus, "Comment", _question(post)),
                (_plane, "Share it", "with a colleague who needs it"))
        y = 280
    step = 170 if post.get("cta_text") else 250
    for icon, head, sub in rows:
        icon(d, MARGIN, y + 8, c["accent"], s=60)
        d.text((MARGIN + 120, y), head, font=font("ExtraBold", 62), fill="#FFFFFF")
        sf, sl, ss = fit(d, sub, "Regular", 40, 28, W - 2 * MARGIN - 120, 112, 1.3)
        draw_lines(d, sl, sf, ss, MARGIN + 120, y + 84, c["muted_text"], 1.3)
        y += step
    d.text((MARGIN, y + 10), "More: link in bio", font=font("Bold", 46), fill=HLT(True, c["accent"]))
    x, yy = MARGIN, y + 100
    nets = post.get("networks") or (["instagram", "facebook"] + [n for n in ("threads", "bluesky") if cfg.get(f"{n}_handle")] + ["linkedin"])
    for n in nets:
        if paste_logo(img, f"icon-{n}", x, yy, height=48):
            x += 70
    d.text((x + 10, yy + 2), cfg["handle"], font=font("SemiBold", 38), fill="#FFFFFF")
    return img


def facebook_single(post, cfg):
    """Facebook: immagine singola che riassume il post (il testo lungo va nella didascalia). Con design_v3 nello
    stesso stile dei caroselli: bianco e nero (la Scienza su bianco), titolo serif, passi nel colore del tipo."""
    global CUBE_V2, EDITORIAL, RUBRIC_FOOT, GLOW
    EDITORIAL = bool(cfg.get("design_v3"))
    CUBE_V2 = bool(cfg.get("cube_v2"))
    GLOW = bool(cfg.get("glow", True))
    RUBRIC_FOOT = None
    if EDITORIAL:
        cfg = style_cfg(post, cfg)
    c = cfg["colors"]
    navy, accent = c["background"], c["accent"]
    light = EDITORIAL and SCIENCE
    bg = "#FFFFFF" if light else navy
    ink = c["text"] if EDITORIAL else "#FFFFFF"
    dark = not light
    hl = hlc(dark, accent) if EDITORIAL else accent
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 14), fill=accent)
    sym = paste_logo(img, "logo-symbol" if light else "logo-symbol-light", MARGIN, 90, height=110)
    if sym:
        paste_logo(img, "logo-wordmark" if light else "logo-wordmark-light", MARGIN + sym[0] + 20, 100, height=80)
    cat = post.get("category", "Research methods").upper()
    if EDITORIAL:
        pw = poster_pill(d, cat, MARGIN, 280, *pill_colors(c, dark))
        extra_pills(d, post, MARGIN + pw + 16, 280, bg, ink)
        top = 380
    else:
        d.text((MARGIN, 290), cat, font=font("Bold", 34), fill=accent)
        top = 350
    fnt, lines, size = fit(d, post["title"], H_("ExtraBold"), 84, 54, W - 2 * MARGIN, 330, 1.1)
    if EDITORIAL:
        y = draw_rich(d, post["title"], post.get("title_highlight") or "", fnt, size, MARGIN, top, W - 2 * MARGIN, ink,
                      1.1, HLC(c), half=True) + 50
    else:
        y = draw_lines(d, lines, fnt, size, MARGIN, top, "#FFFFFF", 1.1) + 50
    steps = [s["heading"] for s in post.get("slides", [])][:4]
    room = (H - 190 - y) / max(1, len(steps))
    for n, head in enumerate(steps, 1):
        d.rounded_rectangle((MARGIN, y, MARGIN + 80, y + 80), radius=40, fill=hl if EDITORIAL else accent)
        nf = font(H_("ExtraBold"), 46)
        d.text((MARGIN + 40 - d.textlength(str(n), font=nf) / 2, y + 8), str(n), font=nf, fill=bg if EDITORIAL else navy)
        hf, hl_, hs = fit(d, head, "Bold", 46, 32, W - 2 * MARGIN - 120, room - 20, 1.2)
        draw_lines(d, hl_, hf, hs, MARGIN + 120, y + 8, ink, 1.2)
        y += max(110, min(room, len(hl_) * hs * 1.2 + 50))
    site = cfg.get("links_page_url", "").replace("https://", "").rstrip("/")
    d.text((MARGIN, H - 110), site, font=font("SemiBold", 36), fill=(c["muted"] if EDITORIAL else c["muted_text"]))
    if EDITORIAL:
        cube_texture(img, f"fb-{post.get('id') or post['title']}", c["accent"], dark, keep_out=[(MARGIN - 20, H - 150, W - MARGIN, H - 40)],
                     density=0.5)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92, optimize=True)
    return buf.getvalue()


def _accent(post, cfg):
    """Colore d'accento per tipo di post: bandi, annunci, posizioni."""
    if post.get("kind") == "grant":
        cfg = {**cfg, "colors": {**cfg["colors"], "accent": cfg.get("grant_accent", "#FFB547")}}
    if post.get("accent"):
        cfg = {**cfg, "colors": {**cfg["colors"], "accent": post["accent"]}}
    if post.get("kind") == "positions":
        cfg = {**cfg, "colors": {**cfg["colors"], "accent": cfg.get("positions_accent", "#A78BFA")}}
    return cfg


def single_cover(post, cfg):
    """Copertina come immagine singola (Bluesky): senza «Swipe» e senza numero di pagina. JPEG in byte."""
    global CUBE_V2, EDITORIAL, RUBRIC_FOOT, GLOW
    CUBE_V2 = bool(cfg.get("cube_v2"))
    GLOW = bool(cfg.get("glow", True))
    EDITORIAL = bool(cfg.get("design_v3"))
    RUBRIC_FOOT = RUBRIC_STYLE.get(post.get("rubric")) if EDITORIAL else None
    cfg = style_cfg(post, cfg)
    kind = post.get("kind")
    img = (grant_cover if kind == "grant" else positions_cover if kind == "positions" else cover)(post, cfg, None)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92, optimize=True)
    return buf.getvalue()


def decorate_inner(pages, post, cfg):
    """Cubetti discreti anche sulle slide interne (angoli e spazi vuoti), solo con config «cube_v2»."""
    if not CUBE_V2:
        return pages
    for i, img in enumerate(pages[1:], start=1):
        bg = img.getpixel((W // 2, H - 30))
        dark = sum(bg[:3]) < 384
        cube_texture(img, f"{post.get('id') or post.get('title')}-{i}", cfg["colors"]["accent"], dark, density=0.3)
    return pages


def free_band(img, top_min=330, bottom=H - 175, min_h=150):
    """Spazio vuoto sotto il testo di una slide: (y0, y1) se c'è almeno `min_h` px liberi, altrimenti None.
    Il testo si riconosce dalle righe con molti pixel diversi dal fondo (i cubetti sparsi non contano)."""
    import numpy as np
    a = np.asarray(img.convert("RGB")).astype(int)
    bg = a[H - 20, W // 2]
    diff = (np.abs(a[:, MARGIN:W - MARGIN] - bg).sum(axis=2) > 60).sum(axis=1)
    rows = [y for y in range(top_min - 150, bottom) if diff[y] > 45]
    last = max(rows) if rows else top_min - 150
    y0, y1 = last + 30, bottom
    return (y0, y1) if y1 - y0 >= min_h else None


def fill_picture(img, band, picture, accent):
    """Incolla l'immagine nello spazio vuoto: larghezza del testo, angoli arrotondati, contorno nel colore del tipo."""
    y0, y1 = band
    h = int(min(y1 - y0, 600))
    w = W - 2 * MARGIN
    top = y0 + (y1 - y0 - h) // 2
    pic, mask = _rounded(picture, w, h, 28)
    img.paste(pic, (MARGIN, top), mask)
    ImageDraw.Draw(img).rounded_rectangle((MARGIN, top, W - MARGIN, top + h), radius=28, outline=accent, width=3)
    return img


FILL_VISUALS = [      # (parole del testo, prompt illustrazione, ricerca foto) per le schede senza immagine
    (("stroke", "neuro", "brain"), "a clinician and a patient doing a walking exercise in a rehabilitation gym", "stroke rehabilitation therapy"),
    (("rehabilitation", "physio", "therapy"), "a physiotherapist helping a patient with a movement exercise", "physiotherapy rehabilitation"),
    (("engineering", "robot", "exoskeleton", "device", "sensor"), "a wearable rehabilitation robot on a mannequin in a lab", "rehabilitation robot exoskeleton"),
    (("grant", "budget", "proposal", "funding", "call"), "a researcher at a desk preparing a grant application with a checklist", "grant proposal writing desk"),
    (("phd", "post-doc", "postdoc", "fellow", "faculty", "professor", "lecturer", "assistant"), "researchers collaborating in a university laboratory", "university research laboratory team"),
    (("data", "statistic", "analysis"), "a researcher analysing charts on a laptop", "data analysis research"),
]


def fill_meta(text, extra=""):
    """Slide-tipo {heading, body, image_prompt, photo_query} per un riempitivo coerente con il tema del testo."""
    low = f"{text} {extra}".lower()
    for words, prompt, query in FILL_VISUALS:
        if any(w in low for w in words):
            return {"heading": text[:80], "body": extra or text, "image_prompt": prompt, "photo_query": query}
    return {"heading": text[:80], "body": extra or text, "image_prompt": "researchers working together in a clinical research laboratory",
            "photo_query": "clinical research laboratory"}


def fill_gaps(pages, metas, post, cfg):
    """Riempie con un'immagine pertinente lo spazio vuoto delle schede (config «fill_gaps» con design_v3).
    metas[i] = slide-tipo della pagina i, oppure None (copertina, chiusura, pagine già illustrate)."""
    if not (cfg.get("design_v3") and cfg.get("fill_gaps", True)) or post.get("no_images"):
        return pages                          # annunci e post senza immagini: niente foto di riempimento
    limit, used = int(cfg.get("max_fill_images", 3)), 0
    for i, meta in enumerate(metas):
        if meta is None or used >= limit:
            continue
        band = free_band(pages[i])
        if not band:
            continue
        print(f"Scheda {i + 1}: spazio libero di {band[1] - band[0]} px, cerco un'immagine su «{meta.get('photo_query', '')}»")
        pic = images.generate(dict(meta), cfg, 1024, 640)
        if pic is None:
            continue
        fill_picture(pages[i], band, pic, HL if (MONO and HL) else cfg["colors"]["accent"])
        used += 1
    return pages


MONO_COLORS = {"background": "#0A0A0A", "accent": "#F2F2F2", "text": "#FFFFFF", "muted_text": "#CFCFCF", "muted": "#8A8A8A"}


def set_mono(cfg):
    """Imposta il bianco e nero (config «mono»): palette di grigi per tutto, e come colore speciale l'accento
    del tipo di post (HL), usato solo per le evidenziazioni del testo."""
    global MONO, HL, PAPER, INK_MUTED, SCIENCE, LOGO_ACCENT
    MONO = bool(cfg.get("mono"))
    LOGO_ACCENT = cfg["colors"]["accent"]
    HL = cfg["colors"]["accent"] if MONO else None
    SCIENCE = bool(MONO and cfg.get("_science"))
    PAPER, INK_MUTED = ("#FFFFFF" if SCIENCE else "#F2F2F2", "#666666") if MONO else ("#F3F6F9", "#5B7186")


def mono_cfg(cfg):
    """Config con la palette di grigi; l'accento originale resta in HL (chiamare set_mono prima)."""
    if not cfg.get("mono"):
        return cfg
    cols = {**cfg["colors"], **MONO_COLORS}
    if cfg.get("_science"):             # Scienza: nero su bianco (il fondo scuro resta per le targhette interne)
        cols.update(text="#0A0A0A", muted_text="#3A3A3A", muted="#767676", accent="#0A0A0A")
    return {**cfg, "colors": cols}


def style_cfg(post, cfg):
    """Palette del tipo di post (accento, bianco e nero, tema) e flag di stile: la stessa per caroselli, Bluesky e Facebook."""
    if post.get("kind") == "grant":   # i bandi hanno un colore d'accento proprio, per riconoscerli a colpo d'occhio
        cfg = {**cfg, "colors": {**cfg["colors"], "accent": cfg.get("grant_accent", "#FFB547")}}
    if post.get("accent"):   # post speciali (annunci): colore d'accento proprio
        cfg = {**cfg, "colors": {**cfg["colors"], "accent": post["accent"]}}
    if post.get("kind") == "positions":
        cfg = {**cfg, "colors": {**cfg["colors"], "accent": cfg.get("positions_accent", "#A78BFA")}}
    if BRAND_V4 and post_line(post) in V4_ACCENT:   # brand v4: un colore fisso per rubrica, come nel logo
        cfg = {**cfg, "colors": {**cfg["colors"], "accent": V4_ACCENT[post_line(post)]}}
    if cfg.get("mono"):                   # una palette per linea: azzurrino (metodologia e scienza), giallo, violetto
        line = post_line(post)
        if line in ("methods", "science"):
            cfg = {**cfg, "colors": {**cfg["colors"], "accent": V4_ACCENT[line] if BRAND_V4 else azure_for(post)},
                   "cover_theme": "light" if (line == "science" and not BRAND_V4) else "dark",
                   "_science": line == "science" and not BRAND_V4}   # v4: Latest Science su fondo scuro, accento bianco
        else:
            cfg = {**cfg, "cover_theme": "dark", "_science": False}
    if cfg.get("light_all"):              # dal 20/12 tutti i post nero su bianco (config «light_all»): copertina chiara
        cfg = {**cfg, "cover_theme": "light", "_science": True}   # e slide interne con la palette «scienza»
    set_mono(cfg)                         # da qui l'accento del tipo resta in HL (evidenziazioni, cubetti)
    cfg = mono_cfg(cfg)
    return cfg


def render_carousel(post, cfg):
    """Copertina, slide di contenuto, chiusura. Le slide in posizione pari (2, 4, 6…) hanno anche un'immagine AI."""
    global CUBE_V2, EDITORIAL, RUBRIC_FOOT, GLOW
    CUBE_V2 = bool(cfg.get("cube_v2"))
    GLOW = bool(cfg.get("glow", True))
    EDITORIAL = bool(cfg.get("design_v3"))
    RUBRIC_FOOT = RUBRIC_STYLE.get(post.get("rubric")) if EDITORIAL else None
    cfg = style_cfg(post, cfg)
    if post.get("kind") == "positions":   # raccolta settimanale di posizioni: senza illustrazioni AI
        jobs = post.get("jobs", [])
        total = len(jobs) + 2 + bool(post.get("facts"))
        pages = [positions_cover(post, cfg, total)]
        pages += [position_slide(j, i, cfg, i + 1, total) for i, j in enumerate(jobs, start=1)]
        if post.get("facts"):                      # rubrica Career Path: glossario dei ruoli
            pages.append(facts_slide(post, cfg, len(pages) + 1, total))
        pages.append(closing(post, cfg, total))
        metas = [None] + [fill_meta(j.get("title", ""), f"{j.get('topic') or ''} {j.get('institution') or ''}") for j in jobs]
        metas += [fill_meta(post.get("facts_label", "positions roles"), "phd post-doc faculty")] * bool(post.get("facts")) + [None]
        fill_gaps(pages, metas, post, cfg)
        decorate_inner(pages, post, cfg)
        out = []
        for img in pages:
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=92, optimize=True)
            out.append(buf.getvalue())
        return out
    has_facts = bool(post.get("facts"))
    has_numbers = bool(post.get("numbers"))
    extra = post.get("extra_facts")               # rubrica Before you apply: consigli in una slide in più
    v2 = cfg.get("carousel_v2", True) and not post.get("kind")     # metodologia: regola e CTA su slide separate
    merge = v2 and cfg.get("merge_takeaway_cta", True)          # regola e invito all'azione nella stessa slide
    import sources
    src = sources.META.get(post.get("id")) if (v2 and cfg.get("source_slide")) else None
    lay = bool(post.get("lay_abstract")) and v2      # Latest Science lay abstract: hook, gap, take home, fonte (Harvard)
    if lay:
        src = sources.lay_reference(post, src)       # pagina 4 sempre presente: titolo + reference Harvard
    story = lay and bool(post.get("lay_story"))        # formato a 7 pagine: hook, contesto (con immagine), metodo, dato, significato, fonte, invito
    total = (len(post["slides"]) + 2 + bool(src) + story) if lay else len(post["slides"]) + 2 + has_facts + has_numbers + bool(extra) + bool(v2 and not merge) + bool(src)
    use_images = cfg.get("ai_images", True) and not post.get("no_images")
    max_images = int(cfg.get("max_images_v3", 3)) if cfg.get("design_v3") else int(cfg.get("max_images_per_post", 2))
    used = 0
    if post.get("kind") == "grant" and cfg.get("grant_cover_photo") and post.get("id") not in images.COVER_CACHE:
        images.cover_photo(post, cfg)          # foto vera per la copertina del bando (se Pixabay ne ha una adatta)
    if (EDITORIAL and not post.get("kind") and cfg.get("cover_photo_methods", True) and post.get("id") not in images.COVER_CACHE
            and not post.get("no_images")                       # post solo testo: niente foto in copertina
            and (post.get("area") or post.get("rubric") == "Clinical Insights")):
        images.cover_photo(post, cfg)          # regola: foto in copertina solo per post di un'area clinica o Clinical Insights
    pages = [grant_cover(post, cfg, total) if post.get("kind") == "grant" else cover(post, cfg, total)]
    metas = [None]
    facts_first = has_facts and post.get("facts_first")
    if has_numbers:                                          # post speciali: i numeri subito dopo la copertina
        pages.append(numbers_slide(post, cfg, 2, total))
        metas.append(None)
    if facts_first:
        pages.append(facts_slide(post, cfg, len(pages) + 1, total))
        metas.append(fill_meta(post.get("facts_label", "key facts"), post.get("title", "")))
    planned = bool(post.get("visuals_planned"))      # visuals.plan: schema, figura, foto o niente, slide per slide
    for i, slide in enumerate(post["slides"], start=1):
        index = len(pages) + 1
        picture = None
        fixed = images.SLIDE_CACHE.get(post.get("id")) if (story and index == 2) else None
        if fixed is not None:                      # seconda pagina: immagine generata dal paper (ChatGPT)
            pages.append(illustrated(slide, i, cfg, index, total, fixed))
            metas.append(None)
            continue
        if planned:
            import visuals
            v = (slide.get("visual") or {}).get("type")
            if v in ("diagram", "figure"):
                picture = visuals.picture_for(post, slide, {**cfg["colors"], "accent": HL or cfg["colors"]["accent"]})
            elif v == "photo" and use_images and used < max_images:
                print(f"Cerco la foto per la slide {index}: {slide.get('photo_query', '')}")
                picture = images.generate(slide, cfg)
                used += 1
            if picture is not None:
                pages.append(illustrated(slide, i, cfg, index, total, picture))
            else:
                pages.append(content(slide, i, cfg, index, total))
            metas.append(None)                    # niente foto di riempimento: l'immagine c'è solo se serve
            continue
        if use_images and index % 2 == 0 and used < max_images:
            print(f"Genero l'immagine per la slide {index}: {slide['heading']}")
            picture = images.generate(slide, cfg)
            used += 1
        if picture is not None:
            pages.append(illustrated(slide, i, cfg, index, total, picture))
            metas.append(None)
        else:
            pages.append(content(slide, i, cfg, index, total))
            metas.append(slide)
    if has_facts and not facts_first:
        pages.append(facts_slide(post, cfg, len(pages) + 1, total))
        metas.append(fill_meta(post.get("facts_label", "key facts"), post.get("title", "")))
    if extra:
        pages.append(facts_slide({**post, "facts": extra["rows"], "facts_label": extra["label"]},
                                 cfg, len(pages) + 1, total))
        metas.append(fill_meta(extra.get("label", "grant tips"), "grant proposal budget funding"))
    if lay:                                   # pagina 3: take home (con salva/commenta/condividi), pagina 4: fonte
        pages.append(rule_slide(post, cfg, len(pages) + 1, total, with_cta=not story))
        if src:
            pages.append(source_slide(post, cfg, len(pages) + 1, total, src, None))
        if story:
            pages.append(cta_slide(post, cfg, len(pages) + 1, total))
    elif src:                                 # l'articolo di origine, prima del messaggio finale
        pages.append(source_slide(post, cfg, len(pages) + 1, total, src, sources.THUMBS.get(post.get("id"))))
    if lay:
        pass
    elif v2 and merge:
        pages.append(rule_slide(post, cfg, len(pages) + 1, total, with_cta=True))
    elif v2:
        pages.append(rule_slide(post, cfg, len(pages) + 1, total))
        pages.append(cta_slide(post, cfg, len(pages) + 1, total))
    else:
        pages.append(closing(post, cfg, total))
    metas += [None] * (len(pages) - len(metas))
    fill_gaps(pages, metas, post, cfg)
    decorate_inner(pages, post, cfg)
    out = []
    for img in pages:
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=92, optimize=True)
        out.append(buf.getvalue())
    return out
