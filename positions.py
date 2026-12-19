"""Posizioni accademiche (PhD, post-doc, faculty) in ricerca clinica riabilitativa:
raccolta dai portali di annunci, verifica sull'annuncio originale, pagina pubblica e post settimanale."""

import csv
import hashlib
import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from html import escape, unescape
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

import content
import grants

ROOT = Path(__file__).resolve().parent
SOURCES_FILE = ROOT / "positions_sources.csv"
ARCHIVE_FILE = "positions.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
           "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/rss+xml;q=0.9,*/*;q=0.8",
           "Accept-Language": "en,it;q=0.8"}
STATUS_FILE = "positions_sources_status.json"
TEXT_CHARS = 40000    # caratteri dell'annuncio mandati a Gemini (config «positions_text_chars»)

# temi: clinica riabilitativa (inglese e italiano)
RX_REHAB = re.compile(
    r"rehabilit|riabilit|physiotherap|fisioterap|physical therap|occupational therap|terapia occupazionale|"
    r"revalidatie|fysiotherap|rehabilitering|fysioterapi|physiotherapie|ergotherap|arbetsterap|rehabilitación|reabilitação|"
    r"rééducation|kinésithérap|klinische forschung|klinisch onderzoek|klinisk forskning|medizintechnik|medische technologie|"
    r"speech (and language )?therap|logoped|stroke|ictus|neurorehab|spinal cord injur|brain injur|"
    r"parkinson|multiple sclerosis|sclerosi multipla|cerebral palsy|amputee|prosthet|orthot|exoskeleton|"
    r"motor (control|recovery|learning)|gait|mobility|disabilit|chronic pain|musculoskeletal|"
    r"sports? (medicine|physiotherapy)|cardiac rehab|pulmonary rehab|geriatric|frailty|falls? prevention|"
    # ricerca clinica e ingegneria clinica/biomedica (focus esteso)
    r"clinical (research|trials?|epidemiolog|science|academic|investigat)|trialist|biostatist|epidemiolog|"
    r"health (services|data|technolog|informatics)|digital health|implementation science|"
    r"biomedical engineer|bioengineer|clinical engineer|rehabilitation engineer|medical (devices?|imaging|physics|technolog)|"
    r"ricerca clinica|ingegneria (biomedica|clinica)|bioingegneria|medicina fisica|neuroriabilit|studi clinici|"
    # settori scientifico-disciplinari italiani: scienze riabilitative, statistica medica, bioingegneria
    r"physiatr|fisiatri|physical medicine|orthop(a)?edic|ortoped|musculoskeletal|rheumatolog|reumatolog|"
    r"neurolog|epilep|oncolog|haematolog|hematolog|ematolog|rare diseases?|malattie rare|clinical genetic|genetica medica|"
    r"neuropsycholog|neuropsicolog|cognitive rehabilit|riabilitazione cognitiva|p(a)?ediatric|pediatri|neonatolog|neonatal|"
    r"child health|radiolog|diagnostic imaging|diagnostica per immagini|radiotherap|radioterapi|nuclear medicine|"
    r"medicina nucleare|neuroimaging|human genetics|medical genetics|genetic counsel|consulenza genetica|"
    r"clinical genomics|autoimmun|arthritis|lupus|MED/36|MED/38|MED/16|MED/03|M-PSI/02|"
    r"MED/48|MEDS-26|MED/34|MEDS-19|06/F4|MED/01|MEDS-24|ING-IND/34|IBIO-01|sperimentazion\w* clinic|scienze riabilitative|"
    # focus esteso (11/2026): psicologia clinica, invecchiamento, sanità digitale e AI, ruoli della ricerca clinica
    r"ageing|aging|gerontolog|geriatri|psycholog|psicolog|dementia|demenz|alzheimer|"
    r"health data|data science.{0,20}health|medical (ai|artificial intelligence)|ai in (medicine|health)|clinical ai|"
    r"research nurse|infermier\w* di ricerca|data manager|study coordinator|trial (coordinator|manager)|"
    r"clinical research (coordinator|associate)|collaborator\w* professional\w* di ricerca|"
    # Asia e America Latina: termini in spagnolo, portoghese, cinese, giapponese, coreano
    r"investigaci[oó]n cl[ií]nica|ensayos? cl[ií]nicos?|pesquisa cl[ií]nica|ensaios? cl[ií]nicos?|epidemiolog[ií]a|"
    r"kinesiolog|terapia ocupacional|fonoaudiolog|ci[eê]ncias? da sa[uú]de|ciencias de la salud|medicina|enfermer|"
    r"oncolog[ií]a|geriatr[ií]a|psicolog[ií]a|ingenier[ií]a biom[eé]dica|engenharia biom[eé]dica|"
    r"康复|临床|医学|护理|生物医学工程|リハビリ|臨床|医学|看護|재활|임상|의학|간호", re.I)
# per la pertinenza «media»: termini riabilitativi clinici; «rehabilitation» da solo non basta
# (esclude riabilitazione di detenuti, animali, edifici)
RX_CLINICAL_REHAB = re.compile(
    r"clinical (research|trials?|epidemiolog|investigat)|trialist|biostatist|health services|implementation science|"
    r"biomedical engineer|bioengineer|clinical engineer|rehabilitation engineer|medical (devices?|imaging|physics)|"
    r"physiotherap|fisioterap|physical therap|occupational therap|terapia occupazionale|speech (and language )?therap|"
    r"logoped|neurorehab|neuroriabilit|stroke|ictus|spinal cord injur|brain injur|parkinson|multiple sclerosis|"
    r"sclerosi multipla|cerebral palsy|amputee|prosthet|orthot|exoskeleton|motor (control|recovery|learning)|"
    r"(physical|motor|neuro\w*|clinical|cardiac|pulmonary|musculoskeletal|stroke|geriatric|paediatric|pediatric) rehabilit", re.I)
# tipi di posizione scelti: PhD, post-doc e assegni, faculty
RX_POSITION = re.compile(
    r"\bph\.?d\b|doctoral|doctorate|dottorat|studentship|"
    r"post-?doc|postdoctoral|research fellow|assegn\w* di ricerca|"
    r"professor|lecturer|faculty|tenure|\brtd\b|\brtt\b|ricercat\w* a tempo determinato|professore|"
    r"assistant prof|associate prof|reader in|chair in|research (assistant|associate|scientist|officer)|"
    r"clinical academic|clinical research fellow|clinical fellowship|fellowship|bors[ae] di (ricerca|studio)|tecnologo|"
    r"ricercatore sanitario|ricerca sanitaria|contratt\w* di ricerca|incaric\w* (post-?doc|di ricerca)|"
    r"ricercat\w* \w* ?tenure|ricercat\w*.{0,40}\b(iii|terzo) livello|"
    r"research nurse|infermier\w* di ricerca|data manager|study coordinator|trial (coordinator|manager)|"
    r"clinical research (coordinator|associate)|collaborator\w* professional\w* di ricerca|"
    r"pos-?doc|p[oó]s-?doutor|posdoctora|doctorado|doutorado|becas? (doctoral|posdoctoral|de investigaci)|"
    r"bolsas? (de )?(p[oó]s|pesquisa|doutorado|PD|DR)|profesor|docente|investigador|pesquisador|"
    r"concurso (docente|acad[eé]mico|p[uú]blico)|博士后|教授|研究员|讲师|博士研究生|ポスドク|教員|研究員|助教|准教授|"
    r"교수|박사후|연구원|faculty recruitment|recruitment of faculty", re.I)
RX_MEDIUM_TITLE = re.compile(
    r"clinical|patient|trial|epidemiolog|public health|population health|global health|rehabilit|physiother|"
    r"occupational therap|speech|medic(al|ine)|health sciences|nursing|psychiatr|orthopa|anaesthes|anesthes|gastro|"
    r"obstetric|pharmac|biostat|biomedical|bioengineer|medical imaging|\bmri\b|device|radiolog|imaging|"
    r"p(a)?ediatr|neonat|child health|rheumat|neuropsycholog|cognitive|genetic counsel|human genetics", re.I)
RX_MEDIUM_TEXT = re.compile(r"clinical (studies|study|data|text|trials?|research|practice)|patients?\b|pharmacoepidemiolog|"
                            r"exercise physiolog|adverse (drug )?(events?|reactions?)|rehabilit|physiotherap", re.I)
RX_CLOSED = re.compile(
    r"(this (position|vacancy|job|posting|advert(isement)?) (has been|is now|is) (closed|filled|expired)|"
    r"(position|vacancy|job) (has been )?filled|no longer (accepting applications|available|open)|"
    r"applications? (are|is) (now )?closed|this job has expired|posizione (chiusa|coperta)|bando scaduto|"
    r"candidature (chiuse|scadute))", re.I)
TYPES = {"phd": "PhD", "postdoc": "Post-doc", "research": "Research assistant / associate",
         "clinical": "Clinical academic & fellowship", "faculty": "Faculty"}

VERIFY_PROMPT = """You check ONE academic job advertisement for a public list of open positions in clinical
research, clinical and biomedical engineering and rehabilitation. Use ONLY the text of the advertisement
below; never guess.

Return:
- is_open_position: "yes" if it is an open academic position you can apply for, "no" if it is closed,
  expired, a news item, a course, a list of jobs or not a position, "unclear" otherwise.
- position_type: "phd" (PhD, doctoral studentship, dottorato), "postdoc" (post-doctoral position,
  research fellow, assegno di ricerca), "research" (research assistant, research associate, research
  scientist or officer, borsa di ricerca, tecnologo, clinical research coordinator, trial manager, research
  nurse, clinical data manager, collaboratore professionale di ricerca), "clinical" (clinical academic post, clinical research
  fellowship or training fellowship for clinicians and therapists), "faculty" (assistant/associate/full
  professor, lecturer, reader, tenure-track, RTD/RTT), or "other".
- relevance: "high" if the position is about rehabilitation research (rehabilitation, physiotherapy,
  occupational or speech therapy, neurorehabilitation, stroke, spinal cord or brain injury, Parkinson, MS,
  prosthetics, rehabilitation engineering, disability, motor recovery, physical and rehabilitation medicine,
  orthopaedic or musculoskeletal rehabilitation, sports medicine, cancer rehabilitation, healthy ageing
  interventions, neuropsychology and cognitive rehabilitation, paediatric rehabilitation); "medium" if it is
  clinical research in any medical field, especially neurology, neuropsychology, orthopaedics, rheumatology and
  autoimmune diseases, paediatrics and neonatology, radiology, imaging and radiotherapy, geriatrics, oncology,
  haematology, clinical and human genetics and rare diseases, clinical and health psychology, ageing and
  geriatrics, dementia, digital health and AI or data science applied to patient care (clinical trials,
  studies with patients, clinical epidemiology, biostatistics for clinical studies, health services or
  implementation research) or clinical/biomedical engineering applied
  to patients or health care (medical devices, imaging, digital health), or if rehabilitation is one
  clearly stated part of the role; "low" for basic or preclinical science without patients (molecular or
  cell biology, basic genetics or genomics, animal models, drug discovery) and for non-health roles.
- area: "rehabilitation", "clinical" (clinical research in another medical field) or "engineering"
  (clinical or biomedical engineering), the main one.
- title: the official job title, in English (translate if needed), max 120 characters.
- institution: the university or institute, as named in the text.
- country: the country of the position, in English.
- city: the city, or "".
- deadline: application deadline as YYYY-MM-DD, or "" if not stated.
- deadline_evidence: the sentence or phrase of the text, copied word for word, that states the deadline
  ("" if none).
- summary: 35-60 words in English: research topic, main tasks, key requirements. Factual, no hype.
- topic: the research topic in 3-8 English words (e.g. "Robot-assisted gait rehabilitation after stroke").
- ssd: for Italian positions, the scientific-disciplinary sector exactly as written (e.g. "MEDS-19/A",
  "MED/34", "ING-IND/34", with its name if given); "" if not written.
- duration: the contract length as stated, in English (e.g. "36 months", "3 years", "Permanent",
  "12 months, renewable"); "" if not stated.
- street_address, postal_code, region: the workplace street address, postal code and region/state/province,
  copied from the text; "" for each one not written in the advertisement (never guess or look up).
- salary_min, salary_max: the gross salary numbers stated in the text (digits only, no separators), "" if
  not stated; salary_currency: ISO code (EUR, GBP, USD, SEK...); salary_unit: "YEAR", "MONTH", "WEEK",
  "HOUR" or "NONE"; salary_evidence: the phrase of the text that states the salary, copied word for word ("" if none).

ADVERTISEMENT ({url}):
{text}"""

VERIFY_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "is_open_position": {"type": "STRING", "enum": ["yes", "no", "unclear"]},
        "position_type": {"type": "STRING", "enum": ["phd", "postdoc", "research", "clinical", "faculty", "other"]},
        "relevance": {"type": "STRING", "enum": ["high", "medium", "low"]},
        "area": {"type": "STRING", "enum": ["rehabilitation", "clinical", "engineering"]},
        "title": {"type": "STRING"}, "institution": {"type": "STRING"}, "country": {"type": "STRING"},
        "city": {"type": "STRING"}, "deadline": {"type": "STRING"}, "deadline_evidence": {"type": "STRING"},
        "summary": {"type": "STRING"}, "topic": {"type": "STRING"}, "ssd": {"type": "STRING"},
        "duration": {"type": "STRING"},
        "street_address": {"type": "STRING"}, "postal_code": {"type": "STRING"}, "region": {"type": "STRING"},
        "salary_min": {"type": "STRING"}, "salary_max": {"type": "STRING"}, "salary_currency": {"type": "STRING"},
        "salary_unit": {"type": "STRING", "enum": ["YEAR", "MONTH", "WEEK", "HOUR", "NONE"]}, "salary_evidence": {"type": "STRING"},
    },
    "required": ["is_open_position", "position_type", "relevance", "area", "title", "institution", "country", "city",
                 "deadline", "deadline_evidence", "summary"],
}


# ---------------------------------------------------------------- archivio
def load_archive():
    try:
        return json.load(open(ROOT / ARCHIVE_FILE, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _id(url):
    return "POS-" + hashlib.sha1(url.split("#")[0].encode()).hexdigest()[:12]


def _date(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- raccolta
def read_sources():
    with SOURCES_FILE.open(encoding="utf-8-sig", newline="") as f:
        return [r for r in csv.DictReader(f, delimiter=";") if (r.get("url") or "").startswith("http")]


def _rss_items(xml_text):
    root = ET.fromstring(xml_text.encode() if isinstance(xml_text, str) else xml_text)
    out = []
    for it in root.iter():
        if it.tag.split("}")[-1] not in ("item", "entry"):
            continue
        get = lambda name: next((c for c in it if c.tag.split("}")[-1] == name), None)
        t, l, d = get("title"), get("link"), get("description") or get("summary")
        link = (l.text or l.get("href") or "").strip() if l is not None else ""
        out.append({"title": unescape((t.text or "").strip()) if t is not None else "", "url": link,
                    "snippet": grants.html_to_text(d.text or "")[:600] if d is not None else ""})
    return out


RX_BANDO = re.compile(r"\b(bando|bandi|avviso|selezion\w*|concorso|call for applications)\b", re.I)


def _html_items(html, base, extra=None):
    """Link degli annunci in una pagina di risultati: il testo del link deve sembrare una posizione."""
    out, seen = [], set()
    host = urlparse(base).netloc
    for m in re.finditer(r'<a\s[^>]*href="([^"#]+)"[^>]*>(.*?)</a>', html, re.I | re.S):
        href, text = m.group(1), grants.html_to_text(m.group(2))
        url = urljoin(base, unescape(href))
        if (len(text) < 12 or len(text) > 220 or url in seen or urlparse(url).netloc != host
                or not (RX_POSITION.search(text) or (extra and extra.search(text)))):
            continue
        seen.add(url)
        out.append({"title": text, "url": url, "snippet": ""})
    return out[:80]


# ---------------------------------------------------------------- portali costruiti con JavaScript
# Alcuni portali universitari (TU Delft, Aarhus, Twente...) mostrano gli annunci solo dopo l'esecuzione del
# JavaScript: per le fonti di tipo «browser» la pagina si apre con Chromium headless (Playwright), con lo stesso
# User-Agent dichiarato del bot e solo dove robots.txt lo consente.
_BROWSER = {}
import atexit
atexit.register(lambda: close_browser())


def _page():
    if "ctx" not in _BROWSER:
        from playwright.sync_api import sync_playwright
        _BROWSER["pw"] = sync_playwright().start()
        _BROWSER["br"] = _BROWSER["pw"].chromium.launch()
        _BROWSER["ctx"] = _BROWSER["br"].new_context(user_agent=HEADERS.get("User-Agent", ""), locale="en-GB")
    return _BROWSER["ctx"].new_page()


def close_browser():
    if "br" in _BROWSER:
        try:
            _BROWSER["br"].close(); _BROWSER["pw"].stop()
        except Exception:
            pass
        _BROWSER.clear()


def _robots_ok(url):
    import urllib.robotparser
    u = urlparse(url)
    rp = urllib.robotparser.RobotFileParser()
    try:
        r = requests.get(f"{u.scheme}://{u.netloc}/robots.txt", headers=HEADERS, timeout=20)
        rp.parse(r.text.splitlines() if r.status_code == 200 else [])
    except requests.RequestException:
        return True
    return rp.can_fetch(HEADERS.get("User-Agent", "*"), url)


def _render(url):
    """(html, indirizzo finale, link (href, testo) di pagina e iframe) dopo l'esecuzione del JavaScript."""
    if not _robots_ok(url):
        raise RuntimeError("robots.txt non consente la lettura")
    pg = _page()
    try:
        pg.goto(url, wait_until="domcontentloaded", timeout=45000)
        try:
            pg.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            pass
        for _ in range(3):                      # elenchi che si caricano scorrendo
            pg.mouse.wheel(0, 4000)
            pg.wait_for_timeout(700)
        links = []
        for fr in pg.frames:
            try:
                links += fr.eval_on_selector_all("a[href]", "els => els.map(e => [e.href, (e.innerText || '').trim()])")
            except Exception:
                pass
        return pg.content(), pg.url, links
    finally:
        pg.close()


def _browser_items(url):
    html, final, links = _render(url)
    out = {i["url"]: i for i in _html_items(html, final)}
    for href, text in links:                    # anche annunci su portali di candidatura esterni
        text = " ".join(text.split())
        if href.startswith("http") and 12 <= len(text) <= 220 and RX_POSITION.search(text) and href not in out:
            out[href] = {"title": text, "url": href, "snippet": ""}
    return [dict(i, browser=True) for i in list(out.values())[:80]]


INPA_API = "https://portale.inpa.gov.it/concorsi-smart/api/concorso-public-area/search-better?page=0&size=50"
INPA_PAGE = "https://www.inpa.gov.it/bandi-e-avvisi/dettaglio-bando-avviso/?concorso_id={id}"


def _inpa_items(query):
    """Bandi aperti dal portale nazionale del reclutamento (inPA, API pubblica di ricerca): testo, ente,
    sede e scadenza sono i campi ufficiali pubblicati dall'amministrazione."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    body = {"text": query, "categoriaId": None, "regioneId": None, "status": ["OPEN"], "settoreId": None,
            "provinciaCodice": None, "dateFrom": None, "dateTo": None, "livelliAnzianitaIds": None,
            "tipoImpiegoId": None, "salaryMin": None, "salaryMax": None, "enteRiferimentoName": ""}
    r = requests.post(INPA_API, json=body, timeout=45,
                      headers={"User-Agent": "Mozilla/5.0 (compatible; ClinicalResearchChaosBot/1.0; +https://clinicalresearchchaos.com)",
                               "Accept": "application/json", "Content-Type": "application/json"})
    r.raise_for_status()
    if "json" not in r.headers.get("content-type", ""):
        raise RuntimeError(f"inPA ha risposto senza JSON ({r.headers.get('content-type', '')[:40]})")
    out = []
    for c in r.json().get("content", []):
        if c.get("calculatedStatus") not in (None, "OPEN") or not c.get("id"):
            continue
        dl = ""
        try:
            dl = datetime.fromisoformat(c["dataScadenza"].replace("Z", "+00:00")).astimezone(ZoneInfo("Europe/Rome")).date().isoformat()
        except (KeyError, TypeError, ValueError, AttributeError):
            pass
        ente = ", ".join(c.get("entiRiferimento") or [])
        text = grants.html_to_text(c.get("descrizione") or "")
        out.append({"title": grants.html_to_text(c.get("titolo") or "")[:220], "url": INPA_PAGE.format(id=c["id"]),
                    "snippet": text[:600], "inpa": {
                        "text": f"{c.get('titolo', '')}\n\n{text}\n\nEnte: {ente}\nSede: {', '.join(c.get('sedi') or [])}\n"
                                f"Figura ricercata: {c.get('figuraRicercata') or ''}\nPosti: {c.get('numPosti') or ''}\n"
                                f"Scadenza (inPA): {dl}\nLink dell'ente: {c.get('linkReindirizzamento') or ''}",
                        "deadline": dl, "institution": ente, "city": ", ".join((c.get("sedi") or [])[1:2]),
                        "published": (c.get("dataPubblicazione") or "")[:10]}})
    return out


# ---------------------------------------------------------------- ricerca guidata per Paese
# Molti portali di annunci bloccano i programmi (EURAXESS, AcademicPositions) e ogni Paese pubblica altrove:
# Gemini con Google Search cerca, Paese per Paese e nella lingua locale, gli annunci aperti sui siti delle
# università e degli enti. Restituisce solo indirizzi: ogni annuncio si legge e si verifica come gli altri.
# Ogni giorno tocca a un gruppo di Paesi (rotazione): tutti i Paesi in circa quattro giorni.
GUIDED_COUNTRIES = [
    ("Italy", "Italy (universities, IRCCS research hospitals, CNR)", "Italian: ricercatore RTT, assegno/contratto di ricerca, dottorato, riabilitazione, fisioterapia, ingegneria biomedica"),
    ("Spain", "Spain", "Spanish: contrato postdoctoral, investigador, profesor, rehabilitación, fisioterapia"),
    ("Portugal", "Portugal", "Portuguese: investigador, bolsa de investigação, reabilitação, fisioterapia"),
    ("France", "France and Belgium", "French: post-doctorat, chercheur, maître de conférences, rééducation, kinésithérapie"),
    ("Germany", "Germany, Austria and Switzerland", "German: Postdoc, wissenschaftliche Mitarbeiter, Professur, Rehabilitation, Physiotherapie"),
    ("Netherlands", "Netherlands", "Dutch and English"),
    ("Nordics", "Sweden, Norway, Denmark, Finland, Iceland", "English and local languages"),
    ("United Kingdom", "United Kingdom and Ireland", "English"),
    ("United States", "United States", "English"),
    ("Canada", "Canada", "English and French"),
    ("Brazil", "Brazil", "Portuguese: pós-doutorado, bolsa, professor, reabilitação, fisioterapia, engenharia biomédica"),
    ("Latin America", "Mexico, Colombia, Chile, Argentina, Peru, Uruguay", "Spanish: posdoctorado, investigador, profesor, rehabilitación, kinesiología, fisioterapia"),
    ("Japan", "Japan", "Japanese: 公募, 助教, 講師, 特任研究員, リハビリテーション, 理学療法 (and English)"),
    ("South Korea", "South Korea", "Korean: 채용, 박사후연구원, 교수, 재활, 물리치료 (and English)"),
    ("China", "China, Hong Kong, Taiwan, Macau", "Chinese: 招聘, 博士后, 教授, 康复, 物理治疗 (and English)"),
    ("Singapore and Southeast Asia", "Singapore, Malaysia, Thailand, Vietnam, Philippines, Indonesia", "English and local languages"),
    ("India", "India", "English"),
    ("Middle East", "Saudi Arabia, United Arab Emirates, Qatar, Kuwait, Oman, Jordan, Israel, Turkey", "English, Arabic, Hebrew, Turkish"),
    ("Australia", "Australia", "English"),
    ("New Zealand", "New Zealand", "English"),
    ("Africa", "South Africa, Nigeria, Kenya, Ghana, Egypt, Morocco", "English, French, Arabic"),
    ("South Asia", "Pakistan, Bangladesh, Sri Lanka, Nepal", "English"),
    ("Central America and Caribbean", "Costa Rica, Panama, Guatemala, Dominican Republic, Puerto Rico, Cuba, Jamaica", "Spanish and English"),
    ("Eastern Europe", "Poland, Czechia, Slovenia, Croatia, Hungary, Romania, Greece, Baltic states", "English and local languages"),
]
GUIDED_PROMPT = """Search the web for OPEN academic job advertisements (application deadline after {today}, or no deadline
and published in the last 6 weeks) in: {zone}. Search also in {lang}.
Positions: PhD studentships, post-doc, research fellow or research associate, assistant/associate/full professor,
lecturer, tenure-track or fixed-term researcher, clinical academic posts.
Fields: clinical research or clinical trials in any medical area (especially neurology, neuropsychology, orthopaedics,
physical and rehabilitation medicine, rheumatology, paediatrics and neonatology, radiology and medical imaging,
geriatrics, oncology and haematology, clinical genetics and rare diseases; not basic
or preclinical science), rehabilitation, physiotherapy/physical therapy,
occupational therapy, speech therapy, neurorehabilitation, sports medicine, disability and assistive technology,
clinical or biomedical engineering, medical devices, biostatistics or epidemiology for clinical research.
Give the page of each advertisement itself (on the university, hospital or institute website, or on an official
national job portal), not news, not lists of many jobs, not social media.
Answer ONLY with a JSON array, at most 15 items: [{{"title": "...", "institution": "...", "country": "...", "url": "https://..."}}]"""
SKIP_HOSTS = re.compile(r"linkedin|facebook|twitter|x\.com|youtube|wikipedia|indeed|glassdoor|instagram|reddit", re.I)


def guided_groups(today=None, per_day=6):
    today = today or date.today()
    n = len(GUIDED_COUNTRIES)
    start = (today.toordinal() * per_day) % n
    return [GUIDED_COUNTRIES[(start + i) % n] for i in range(min(per_day, n))]


def _grounded(prompt):
    """Gemini con Google Search: testo della risposta e indirizzi delle fonti consultate."""
    import os
    # la ricerca con Google non è nel piano gratuito di Gemini: serve una chiave di un progetto con fatturazione
    key = os.environ.get("GEMINI_SEARCH_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_SEARCH_API_KEY mancante")
    body = {"contents": [{"parts": [{"text": prompt}]}], "tools": [{"google_search": {}}],
            "generationConfig": {"temperature": 0.2}}
    last = ""
    for model in dict.fromkeys([content.GEMINI_MODEL, content.GEMINI_FALLBACK]):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        for attempt in range(2):
            r = requests.post(url, headers={"x-goog-api-key": key}, json=body, timeout=180)
            if r.status_code == 429 or r.status_code >= 500:
                last = f"{model} {r.status_code}"
                content.record_usage("ricerca per Paese", model, status="respinta")
                if content.quota_exhausted(r):
                    break
                time.sleep(20)
                continue
            if not r.ok:
                raise RuntimeError(f"Errore Gemini {r.status_code}: {r.text[:300]}")
            content.record_usage("ricerca per Paese", model, r.json())
            cand = (r.json().get("candidates") or [{}])[0]
            text = "".join(x.get("text", "") for x in (cand.get("content") or {}).get("parts") or [] if not x.get("thought"))
            chunks = [(c.get("web") or {}).get("uri", "") for c in (cand.get("groundingMetadata") or {}).get("groundingChunks") or []]
            return text, chunks
    raise RuntimeError(f"Gemini non disponibile: {last}")


def _resolve(url):
    if "grounding-api-redirect" not in url:
        return url
    try:
        return requests.get(url, allow_redirects=False, timeout=20).headers.get("location") or url
    except requests.RequestException:
        return url


def guided_items(label, zone, lang, today=None):
    today = today or date.today()
    text, chunks = _grounded(GUIDED_PROMPT.format(today=today.isoformat(), zone=zone, lang=lang))
    rows = []
    m = re.search(r"\[.*\]", text, re.S)
    if m:
        try:
            rows = [x for x in json.loads(m.group(0)) if isinstance(x, dict)]
        except ValueError:
            rows = []
    out, seen = [], set()
    for x in rows + [{"url": u} for u in chunks]:
        u = _resolve(str(x.get("url") or "").strip())
        if not u.startswith("http") or u in seen or SKIP_HOSTS.search(urlparse(u).netloc):
            continue
        seen.add(u)
        title = str(x.get("title") or "").strip()
        out.append({"title": title or u, "url": u, "snippet": f"{x.get('institution', '')} {x.get('country', '')}".strip(),
                    "guided": True})
    return out[:20]


def collect(sources=None, guided=True):
    """Annunci candidati da tutte le fonti: titolo con un tipo di posizione e un tema di riabilitazione
    (nel titolo o nell'estratto). Restituisce (candidati, diagnostica per fonte)."""
    from urllib.parse import unquote
    found, report = {}, []
    for src in sources or read_sources():
        try:
            tipo, _, flag = (src.get("tipo") or "").strip().partition(":")
            if tipo == "inpa":      # API inPA: la ricerca è dopo il #
                items = _inpa_items(unquote(urlparse(src["url"]).fragment).replace("+", " "))
            elif tipo == "browser":   # portale costruito con JavaScript
                items = _browser_items(src["url"])
            else:
                r = requests.get(src["url"], headers=HEADERS, timeout=45)
                r.raise_for_status()
                text = r.text
                head = text.lstrip()[:500].lower()
                if head.startswith("<?xml") or "<rss" in head or "<feed" in head:
                    items = _rss_items(text)
                else:   # anche le fonti «rss» che rispondono con una pagina HTML
                    # enti «:tema»: valgono anche i link «bando/avviso/selezione» (bandi in PDF senza tipo nel titolo)
                    items = _html_items(text, src["url"], RX_BANDO if flag == "tema" else None)
            # se la fonte è già una ricerca per tema (es. «rehabilitation»), basta che sia una posizione:
            # la pertinenza la controlla poi Gemini sull'annuncio
            # «:tema» = ente già dedicato a ricerca clinica e riabilitazione (es. IRCCS di neuroriabilitazione):
            # gli annunci passano tutti alla verifica, che decide la pertinenza
            topic_search = flag == "tema" or bool(RX_REHAB.search(unquote(src["url"]).replace("+", " ")))
            kept = 0
            for it in items:
                blob = f"{it['title']} {it['snippet']}"
                if it["url"] and (RX_POSITION.search(blob) or (flag == "tema" and RX_BANDO.search(blob))) \
                        and (topic_search or RX_REHAB.search(blob)):
                    found.setdefault(_id(it["url"]), dict(it, source=src["nome"]))
                    kept += 1
            report.append((src["nome"], len(items), kept, ""))
        except Exception as e:
            report.append((src["nome"], 0, 0, str(e)[:120]))
        time.sleep(1)
    import os
    if guided and not os.environ.get("GEMINI_SEARCH_API_KEY"):
        print("::notice title=Ricerca per Paese::non attiva (serve il secret GEMINI_SEARCH_API_KEY di un progetto con fatturazione)")
    elif guided:
        for label, zone, lang in guided_groups():
            name = f"Ricerca web – {label}"
            try:
                items = guided_items(label, zone, lang)
                kept = 0
                for it in items:                      # la ricerca è già mirata: la pertinenza la decide la verifica
                    if _id(it["url"]) not in found:
                        found[_id(it["url"])] = dict(it, source=name)
                        kept += 1
                report.append((name, len(items), kept, ""))
            except Exception as e:
                report.append((name, 0, 0, str(e)[:120]))
                if "Gemini non disponibile" in str(e):       # quota finita: inutile provare gli altri Paesi oggi
                    print("::warning title=Ricerca per Paese sospesa::quota Gemini esaurita, si riprende domani")
                    break
            time.sleep(8)
    return found, report


# ---------------------------------------------------------------- verifica
CONFIRM_FIELDS = ("is_open", "type", "relevance", "deadline", "country")


def confirm_candidates(archive, posted, cfg, limit=None, today=None):
    """Secondo parere di un modello forte sulle posizioni ad ALTA PRIORITÀ: pertinenza «high», aperte, ancora
    utilizzabili nel post settimanale e mai confermate. Il forte rilegge l'annuncio con lo stesso prompt; se non è
    d'accordo su un campo che conta, vale il suo risultato (il disaccordo resta in «confirmed.changed»).
    Senza quota dei forti oltre la riserva per i post ci si ferma: si conferma al giro dopo."""
    today = today or date.today()
    limit = int(limit if limit is not None else cfg.get("positions_confirm_per_run", 8))
    done_ids = {pid for p in posted if p.get("kind") == "positions" for pid in p.get("position_ids", [])}
    min_left = today + timedelta(days=int(cfg.get("positions_min_days_left", 10)))
    pool = [(k, v, d) for k, v, d in active(archive, today)
            if v.get("relevance") == "high" and k not in done_ids and not (v.get("confirmed") or {}).get("model")
            and v.get("confirm_tried") != today.isoformat() and (d is None or d >= min_left)]
    pool.sort(key=lambda e: (e[2] is None, e[2] or date.max))
    n = 0
    for k, lite, _ in pool[:limit]:
        try:
            strong = verify({"url": lite["url"], "source": lite.get("source", ""), "title": lite.get("title", "")},
                            task="conferma posizioni")
        except Exception as e:
            if "Gemini non disponibile" in str(e):
                print(f"::notice title=Conferma posizioni ferma::nessun modello forte libero oltre la riserva per i post ({n} confermate)")
                break
            lite["confirm_tried"] = today.isoformat()      # annuncio non rileggibile (es. pagina JavaScript): resta lo screening
            print(f"  Conferma non riuscita per {lite.get('title', '')[:60]}: {str(e)[:120]}")
            continue
        changed = [f for f in CONFIRM_FIELDS if (lite.get(f) or "") != (strong.get(f) or "")]
        if lite.get("deadline") and not strong.get("deadline"):
            strong["deadline"], strong["deadline_evidence"] = lite["deadline"], lite.get("deadline_evidence", "")
            changed = [f for f in changed if f != "deadline"]
        strong["first_seen"] = lite.get("first_seen") or strong["first_seen"]
        strong["confirmed"] = {"model": content.LAST_MODEL, "date": today.isoformat(), "changed": changed}
        archive[k] = strong
        print(f"::notice title=Posizione confermata::{strong['title'][:60]} | {content.LAST_MODEL} | "
              + (f"corretti: {', '.join(changed)}" if changed else "d'accordo con lo screening"))
        n += 1
        time.sleep(3)
    return n


def verify(item, task="verifica posizioni"):
    inpa = item.get("inpa")
    if inpa:            # inPA: il testo ufficiale arriva già dall'API (la pagina pubblica si costruisce via JavaScript)
        text = inpa["text"]
    else:
        r = requests.get(item["url"], headers=HEADERS, timeout=45)
        r.raise_for_status()
        if "pdf" in r.headers.get("content-type", "").lower() or item["url"].lower().split("?")[0].endswith(".pdf"):
            import io
            from pypdf import PdfReader                    # bandi pubblicati in PDF (enti italiani)
            text = " ".join((pg.extract_text() or "") for pg in PdfReader(io.BytesIO(r.content)).pages[:12])
        else:
            text = grants.html_to_text(r.text)
        if item.get("browser") and len(text) < 1500:      # annuncio che si costruisce con JavaScript
            try:
                text = grants.html_to_text(_render(item["url"])[0])
            except Exception as e:
                print(f"  lettura con browser non riuscita: {str(e)[:120]}")
    if not inpa:        # filtro prima di Gemini: pagine che non sono annunci aperti non consumano quota
        if not RX_POSITION.search(text[:30000]):
            raise RuntimeError("la pagina non contiene un tipo di posizione")
        if RX_CLOSED.search(text[:6000]):
            raise RuntimeError("annuncio chiuso o scaduto")
    if len(text) < (120 if inpa else 300):
        raise RuntimeError(f"annuncio troppo breve ({len(text)} caratteri)")
    out = content.gemini_json([{"text": VERIFY_PROMPT.format(url=item["url"], text=text[:TEXT_CHARS])}], VERIFY_SCHEMA, 0.1,
                              task=task)
    ev = (out.get("deadline_evidence") or "").strip()
    deadline = out.get("deadline") if (_date(out.get("deadline")) and ev and grants._simple(ev) in grants._simple(text)) else ""
    if inpa and _date(inpa.get("deadline")):           # la scadenza strutturata di inPA è quella ufficiale
        deadline, ev = inpa["deadline"], f"Scadenza su inPA: {inpa['deadline']}"
    return {
        "status": "ok", "checked": date.today().isoformat(), "first_seen": date.today().isoformat(),
        "url": item["url"], "source": item.get("source", ""),
        "is_open": out.get("is_open_position", "unclear"), "type": out.get("position_type", "other"),
        "relevance": out.get("relevance", "low"), "area": out.get("area", "rehabilitation"),
        "title": content._clip(out.get("title") or item["title"], 140),
        "institution": content._clip(out.get("institution") or (inpa or {}).get("institution", ""), 120),
        "country": content._clip(out.get("country") or ("Italy" if inpa else ""), 60),
        "city": content._clip(out.get("city") or (inpa or {}).get("city", ""), 60),
        "deadline": deadline, "deadline_evidence": content._clip(ev, 200) if deadline else "",
        "summary": content._clip(out.get("summary", ""), 500),
        "topic": content._clip(out.get("topic", ""), 80),
        **_ssd_duration(out, text),
        **_place_salary(out, text),
    }


def _ssd_duration(out, text):
    """SSD e durata solo se compaiono davvero nel testo (il codice SSD; per la durata, il numero)."""
    res = {}
    ssd = (out.get("ssd") or "").strip()
    code = re.match(r"[A-Z]{2,5}(?:-[A-Z]{2,4})?[-/]\d{2}(?:/[A-Z])?", ssd.upper())
    if code and re.sub(r"\W", "", code.group(0)) in re.sub(r"\W", "", text.upper()):
        res["ssd"] = content._clip(ssd, 80)
    dur = (out.get("duration") or "").strip()
    nums = re.findall(r"\d+", dur)
    if dur and (all(n in text for n in nums) if nums else re.search(r"permanent|indeterminato|tenure", text, re.I)):
        res["duration"] = content._clip(dur, 40)
    return res


def _place_salary(out, text):
    """Indirizzo e stipendio solo se scritti davvero nell'annuncio (controllo sul testo): mai stimati."""
    plain = grants._simple(text)
    res = {}
    for k in ("street_address", "postal_code", "region"):
        val = (out.get(k) or "").strip()
        if val and grants._simple(val) in plain:
            res[k] = content._clip(val, 120)
    ev = (out.get("salary_evidence") or "").strip()
    nums = [re.sub(r"\D", "", out.get(k) or "") for k in ("salary_min", "salary_max")]
    cur, unit = (out.get("salary_currency") or "").strip().upper(), (out.get("salary_unit") or "").replace("NONE", "")
    if ev and grants._simple(ev) in plain and nums[0] and re.fullmatch(r"[A-Z]{3}", cur) and unit:
        digits = re.sub(r"\D", "", ev)
        if all(n in digits for n in nums if n):
            res["salary"] = {"min": int(nums[0]), "max": int(nums[1]) if nums[1] else None, "currency": cur, "unit": unit}
    return res


def refresh(archive, limit=25, today=None):
    """Raccoglie gli annunci nuovi e ne verifica fino a `limit`. Restituisce la diagnostica delle fonti."""
    today = today or date.today()
    # fonti in pausa: dopo 3 errori di fila si saltano per 14 giorni, poi si riprova
    try:
        prev = json.load(open(ROOT / STATUS_FILE, encoding="utf-8"))
    except (OSError, ValueError):
        prev = {}
    sources = read_sources()
    paused = {n for n, st in prev.items() if (_date(st.get("pausa_fino")) or date.min) > today}
    found, report = collect([src for src in sources if src["nome"] not in paused])
    status = {}
    for name, n, kept, err in report:
        streak = (prev.get(name, {}).get("errori_di_fila", 0) + 1) if err else 0
        status[name] = {"letti": n, "pertinenti": kept, "errore": err, "data": today.isoformat(), "errori_di_fila": streak}
        if streak >= 3:
            status[name]["pausa_fino"] = (today + timedelta(days=14)).isoformat()
    for name in paused:
        status[name] = dict(prev[name], errore=prev[name].get("errore") or "in pausa")
    json.dump(status, open(ROOT / STATUS_FILE, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    if paused:
        print(f"::notice title=Fonti in pausa::{len(paused)} fonti saltate dopo 3 errori di fila: {', '.join(sorted(paused))[:300]}")
    ok = sum(1 for x in status.values() if not x["errore"])
    print(f"::notice title=Fonti posizioni::{ok} fonti su {len(status)} rispondono; {len(found)} annunci candidati (dettagli in {STATUS_FILE})")
    todo = [(k, v) for k, v in found.items() if k not in archive]
    todo.sort(key=lambda kv: not kv[1].get("guided"))      # prima gli annunci della ricerca per Paese, già mirati
    done = 0
    for k, item in todo[:limit]:
        if not content.checks_allowed():
            print(f"::notice title=Verifica posizioni ferma::quota Gemini di oggi lasciata ai post ({content.gemini_used_today()} richieste usate)")
            break
        try:
            archive[k] = verify(item)
            v = archive[k]
            print(f"::notice title=Posizione verificata::{v['type']} | {v['relevance']} | {v['title'][:70]} | {v['country']} | {v['deadline'] or 'scadenza non indicata'}")
        except Exception as e:
            if "Gemini non disponibile" in str(e):
                print("::warning title=Quota Gemini esaurita::verifica delle posizioni sospesa fino al prossimo run")
                break
            archive[k] = {"status": "failed", "checked": today.isoformat(), "url": item["url"],
                          "source": item.get("source", ""), "error": str(e)[:200]}
        done += 1
        time.sleep(7)
    # pulizia: via le posizioni scadute da più di 30 giorni e gli errori vecchi
    for k in list(archive):
        v = archive[k]
        d = _date(v.get("deadline"))
        old = _date(v.get("first_seen") or v.get("checked")) or today
        if (d and d < today - timedelta(days=30)) or (v.get("status") == "failed" and (today - old).days > 30):
            del archive[k]
    return report


AREA_LABEL = {"rehabilitation": "Rehabilitation research", "clinical": "Clinical research",
              "engineering": "Biomedical engineering"}


UNDATED_DAYS = 45   # posizione senza scadenza: in pagina per 45 giorni da quando l'abbiamo vista (anche validThrough)


def active(archive, today=None):
    """Posizioni da mostrare: verificate, aperte, pertinenti, tipo scelto; scadenza futura,
    oppure non indicata e annuncio visto da meno di 45 giorni."""
    today = today or date.today()
    out = []
    for k, v in archive.items():
        if v.get("status") != "ok" or v.get("is_open") == "no" or v.get("relevance") not in ("high", "medium") \
                or v.get("type") not in TYPES:
            continue
        # pertinenza «media» solo se il tema clinico, di ingegneria clinica o riabilitativo compare davvero nel titolo
        # o nella descrizione: fuori biologia di base, scienze sociali e ingegneria generica (falsi positivi)
        blob = f"{v.get('title', '')} {v.get('summary', '')}"
        if v.get("relevance") == "medium" and not (RX_CLINICAL_REHAB.search(blob) or RX_MEDIUM_TITLE.search(v.get("title", ""))
                                                   or RX_MEDIUM_TEXT.search(blob)):
            continue
        d = _date(v.get("deadline"))
        seen = _date(v.get("first_seen")) or today
        if (d and d >= today) or (not d and (today - seen).days <= UNDATED_DAYS):
            out.append((k, v, d))
    # la stessa posizione può arrivare da più siti: si tiene una sola voce (stesso ente e titolo quasi uguale)
    unique = []
    for e in sorted(out, key=lambda e: (e[1].get("relevance") != "high", e[0])):
        if not any(_same_job(e[1], u[1]) for u in unique):
            unique.append(e)
    return unique


def _same_job(a, b):
    from difflib import SequenceMatcher
    norm = lambda x: " ".join(re.sub(r"[^a-z0-9]+", " ", (x or "").lower()).split())
    same_place = norm(a.get("institution")) == norm(b.get("institution")) or norm(a.get("country")) == norm(b.get("country"))
    return same_place and SequenceMatcher(None, norm(a.get("title")), norm(b.get("title"))).ratio() >= 0.85


def region_of(v):
    country = v.get("country") or ""
    for r, rx in grants.REGION_WORDS.items():
        if re.search(rx, country, re.I):
            return r
    return grants.REGIONS[0] if not country else "Other countries"


# ---------------------------------------------------------------- pagina
PAGE = """<!doctype html>
<html lang="en">
<head>
<!-- Google Analytics 4 -->
<script async src="https://www.googletagmanager.com/gtag/js?id=G-6ZCXVHNT2"></script>
<script>
  window.dataLayer = window.dataLayer || [];
  function gtag(){{dataLayer.push(arguments);}}
  gtag('js', new Date());
  gtag('config', 'G-6ZCXVHNT2');
</script>
<!-- End Google Analytics 4 -->
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title_lead} · {brand}</title>
<meta name="description" content="{description}">
{og}
<link rel="alternate" type="application/rss+xml" title="Academic positions" href="feed-positions.xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;800&display=swap" rel="stylesheet">
<style>
  :root {{ --bg: {bg}; --card: #15304A; --text: #FFFFFF; --muted: {muted}; --soft: {soft}; --accent: {accent}; --teal: {teal}; }}
  * {{ box-sizing: border-box; }}
  html {{ scroll-behavior: smooth; }}
  body {{ margin: 0; background: var(--bg); color: var(--text); font-family: Inter, system-ui, sans-serif; line-height: 1.45; }}
  .bar {{ height: 6px; background: var(--accent); }}
  main {{ max-width: 680px; margin: 0 auto; padding: 28px 16px 48px; }}
  .switch {{ display: inline-block; color: var(--text); text-decoration: none; font-size: 14px; font-weight: 600;
            border: 1px solid var(--muted); border-radius: 999px; padding: 7px 14px; margin-bottom: 18px; }}
  .badge {{ display: inline-block; background: var(--accent); color: var(--bg); font-weight: 800; font-size: 13px;
           letter-spacing: .06em; padding: 6px 14px; border-radius: 999px; }}
  h1 {{ font-size: 30px; font-weight: 800; margin: 14px 0 6px; line-height: 1.15; }}
  .intro {{ color: var(--soft); margin: 0 0 18px; font-size: 15px; }}
  nav.jump {{ display: flex; flex-wrap: wrap; gap: 10px; margin: 0 0 26px; }}
  nav.jump a {{ color: var(--text); text-decoration: none; border: 1px solid var(--muted); border-radius: 999px;
               padding: 8px 14px; font-size: 14px; font-weight: 600; }}
  nav.jump a b {{ color: var(--accent); }}
  section > h2 {{ font-size: 23px; font-weight: 800; margin: 34px 0 4px; }}
  h3.region {{ font-size: 15px; letter-spacing: .04em; text-transform: uppercase; color: var(--accent);
              margin: 24px 0 10px; display: flex; justify-content: space-between; }}
  h3.region span {{ color: var(--muted); font-weight: 600; }}
  .job {{ background: var(--card); border-radius: 18px; padding: 18px 20px; margin-bottom: 12px; border-left: 4px solid var(--accent); }}
  .inst {{ color: var(--soft); font-size: 13px; font-weight: 600; margin-bottom: 6px; }}
  .tag {{ display: inline-block; background: var(--teal); color: var(--bg); font-size: 11px; font-weight: 800;
         letter-spacing: .05em; padding: 2px 8px; border-radius: 999px; margin-left: 6px; vertical-align: 1px; }}
  .job h4 {{ font-size: 17px; margin: 0 0 8px; line-height: 1.3; }}
  .job h4 a {{ color: inherit; text-decoration: none; }}
  .job h4 a:hover {{ text-decoration: underline; }}
  .btns {{ display: flex; flex-wrap: wrap; gap: 8px; }}
  .summary {{ color: var(--soft); font-size: 14px; margin: 0 0 12px; }}
  .row {{ display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; }}
  .deadline {{ font-size: 14px; color: var(--soft); }}
  .deadline b {{ color: var(--text); font-size: 15px; }}
  .soon {{ color: var(--accent); font-weight: 800; font-size: 12px; margin-left: 6px; }}
  a.btn {{ background: var(--accent); color: var(--bg); text-decoration: none; font-weight: 800; font-size: 14px;
           padding: 10px 16px; border-radius: 12px; }}
  a.btn:focus-visible, nav.jump a:focus-visible, .switch:focus-visible {{ outline: 3px solid var(--text); outline-offset: 2px; }}
  .empty {{ color: var(--soft); background: var(--card); border-radius: 18px; padding: 22px; }}
  form.filters {{ background: var(--card); border-radius: 18px; padding: 16px; margin: 0 0 8px; display: grid; gap: 10px;
                 grid-template-columns: 1fr 1fr 1fr; }}
  form.filters label {{ display: grid; gap: 4px; font-size: 12px; font-weight: 700; letter-spacing: .05em; text-transform: uppercase;
                       color: var(--muted); }}
  form.filters label.wide {{ grid-column: 1 / -1; }}
  form.filters input, form.filters select {{ font: 500 15px Inter, system-ui, sans-serif; color: var(--text); background: var(--bg);
                       border: 1px solid var(--muted); border-radius: 10px; padding: 10px 12px; width: 100%; }}
  form.filters .status {{ grid-column: 1 / -1; display: flex; justify-content: space-between; align-items: center; gap: 10px;
                         font-size: 14px; color: var(--soft); }}
  form.filters button {{ background: transparent; color: var(--text); border: 1px solid var(--muted); border-radius: 999px;
                        padding: 6px 12px; font: 600 13px Inter, system-ui, sans-serif; cursor: pointer; }}
  @media (max-width: 560px) {{ form.filters {{ grid-template-columns: 1fr; }} }}
  .nomatch {{ color: var(--soft); background: var(--card); border-radius: 18px; padding: 18px 20px; font-size: 15px; }}
  [hidden] {{ display: none !important; }}
  footer {{ color: var(--muted); font-size: 13px; margin-top: 36px; }}
  footer a {{ color: var(--teal); }}
</style>
</head>
<body>
<div class="bar"></div>
<main>
  {lockup}
  <a class="switch" href="index.html">&larr; Home</a><a class="switch" href="calls.html">Funding calls &rarr;</a><a class="switch" href="trials.html">Find your trial &rarr;</a><a class="switch" href="methodology.html">Design, Reporting &amp; Appraisal &rarr;</a><a class="switch" href="science.html">Latest Science &rarr;</a><a class="switch" href="rss.html">RSS &rarr;</a><br>
  <span class="badge">ACADEMIC POSITIONS</span>
  <h1>Positions in clinical research, engineering and rehabilitation</h1>
  <p class="intro">Open PhD, post-doc and faculty positions in clinical research, clinical and biomedical engineering and
  rehabilitation, from universities and research institutes worldwide, checked against the original advertisement.
  Grouped by position and region, sorted by deadline: use the filters.</p>
  <nav class="jump">{nav}</nav>
{filters}
{sections}
  <footer>
    Positions collected from academic job portals and checked automatically: always read the full advertisement
    before applying.<br>
    Updated {updated} · <a href="https://www.instagram.com/{ig}/">{handle} on Instagram</a> · <a href="rss.html">RSS feed</a>
  </footer>
</main>
</body>
</html>
"""


def _fmt(d):
    return f"{d.day} {d.strftime('%b %Y')}"


def filters_form(n):
    """Filtri della pagina posizioni (parola chiave, dove, area, scadenza): stesso script della pagina bandi."""
    regions = "".join(f'<option value="{escape(r, quote=True)}">{escape(r)}</option>'
                      for r in grants.REGIONS[1:] + ["Other countries"])
    areas = "".join(f'<option value="{k}">{v}</option>' for k, v in
                    (("rehabilitation", "Rehabilitation"), ("clinical", "Clinical research"),
                     ("engineering", "Clinical &amp; biomedical engineering")))
    return f"""  <form class="filters" role="search" aria-label="Filter positions" data-noun="open positions" onsubmit="return false">
    <label class="wide">Search<input type="search" name="q" placeholder="Keyword, institution, city or country (e.g. stroke, trials, Japan)" autocomplete="off"></label>
    <label>Location<select name="where"><option value="">Anywhere</option><option value="italy">Italy</option>{regions}</select></label>
    <label>Area<select name="area"><option value="">All areas</option>{areas}</select></label>
    <label>Deadline<select name="time"><option value="">Any deadline</option><option value="lt30">Closing within 30 days</option>
      <option value="ge30">At least 30 days left</option></select></label>
    <div class="status"><span class="count" aria-live="polite">{n} open positions</span><button type="reset" hidden>Clear filters</button></div>
  </form>"""


PROFILE_RE = re.compile(r"^(?:key\s+)?(?:requirements?|candidates?|applicants?|the (?:ideal|successful) candidate|"
                        r"essential|you (?:will|should|must) (?:have|hold)|eligib|qualifications?|a (?:phd|doctorate))\b", re.I)


def role_profile(summary):
    """Dalla sintesi dell'annuncio (senza AI): una frase sul ruolo e una sul profilo cercato."""
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+(?=[A-Z])", re.sub(r"\s+", " ", summary or "").strip()) if p.strip()]
    prof = [p for p in parts if PROFILE_RE.search(p)]
    role = [p for p in parts if p not in prof]
    return (grants.brief(role[0], 220) if role else "", grants.brief(prof[0], 200) if prof else "")


def job_facts(v, d):
    """Dati chiave di una posizione, come la scheda del post: università, posizione, tema, durata, sede, scadenza."""
    topic = v.get("topic") or ""
    if "…" in topic or len(topic) > 90:
        topic = ""                                   # tema troncato o rovinato: meglio niente
    loc = ", ".join(x for x in (v.get("city"), v.get("country")) if x)
    rows = [("University", v.get("institution")), ("Position", TYPES.get(v.get("type"), "")), ("Topic", topic),
            ("Duration", v.get("duration")), ("Location", loc),
            ("Deadline", f"<b>{_fmt(d)}</b>" if d else "<b>See the advertisement</b>")]
    return [(k, val if k == "Deadline" else escape(val)) for k, val in rows if val]


AD_BTN = ('<a class="btn" href="{url}" target="_blank" rel="noopener" '
          'title="Opens the original job advertisement in a new tab">Read the full advertisement &#8599;</a>')


def build_page(archive, posted, cfg, today=None):
    today = today or date.today()
    featured = {pid for p in posted if p.get("kind") == "positions" for pid in p.get("position_ids", [])}
    entries = active(archive, today)
    key = lambda e: (e[2] is None, e[2] or date.max)
    nav, sections = [], []
    for t, label in TYPES.items():
        items = sorted([e for e in entries if e[1]["type"] == t], key=key)
        nav.append(f'<a href="#{t}">{label} <b>{len(items)}</b></a>')
        parts = [f'  <section id="{t}">', f'    <h2>{label} positions</h2>']
        if not items:
            parts.append('    <p class="empty">No open positions of this type right now.</p>')
        regions = {}
        for e in items:
            regions.setdefault(region_of(e[1]), []).append(e)
        order = grants.REGIONS + ["Other countries"]
        for r in sorted(regions, key=lambda r: order.index(r) if r in order else 99):
            parts.append(f'    <div class="grp">\n    <h3 class="region">{escape(r)} <span>{len(regions[r])}</span></h3>')
            for k, v, d in regions[r]:
                place = ", ".join(x for x in (v.get("institution"), v.get("city"), v.get("country")) if x)
                page = job_slug(k, v)
                share = grants.share_button(grants.site_url(cfg, "jobs/" + page),
                                            f"{v['title']} – {v.get('institution') or 'academic position'}"
                                            + (f" (deadline {_fmt(d)})" if d else ""))
                words = " ".join(x for x in (v.get("title"), place, v.get("summary"), TYPES.get(v.get("type"))) if x).lower()
                attrs = (f'data-region="{escape(r, quote=True)}" data-italy="{"yes" if (v.get("country") or "").lower() == "italy" else "no"}" '
                         f'data-area="{escape(v.get("area") or "rehabilitation", quote=True)}" data-deadline="{d.isoformat() if d else ""}" '
                         f'data-text="{escape(words, quote=True)}"')
                role, profile = role_profile(v.get("summary"))
                facts = job_facts(v, d) + ([("Profile sought", escape(profile))] if profile else [])
                area = AREA_LABEL.get(v.get("area"), "")
                parts.append(f"""    <article class="job kf" id="{k}" {attrs}>
      {f'<div class="inst">{escape(area)}</div>' if area else ""}
      <h4><a href="jobs/{page}.html">{escape(v["title"])}</a></h4>
      {f'<p class="aim">{escape(role)}</p>' if role else ""}
      {grants.facts_html(facts)}
      <div class="btns">{share}{grants.calendar_button(d, v["title"], v["url"], v.get("institution") or "")}{AD_BTN.format(url=escape(v["url"], quote=True))}</div>
    </article>""")
            parts.append("    </div>")
        parts.append("  </section>")
        sections.append("\n".join(parts))
    c = grants.site_palette(cfg)
    desc = (f"{len(entries)} open PhD, postdoc, research fellow and faculty positions in clinical research, rehabilitation, "
            "clinical engineering and health research worldwide, checked against the original advertisement. Updated daily.")
    return PAGE.format(brand=escape(cfg["brand_name"]), handle=escape(cfg["handle"]), ig=cfg["handle"].lstrip("@"),
                       bg=c["background"], muted=c["muted"], soft=c["muted_text"], teal=c["accent"],
                       accent=grants.site_accent(cfg, "positions"), nav="".join(nav), lockup=grants.page_lockup(cfg, "positions"),
                       title_lead=escape(f"{len(entries)} PhD, postdoc & faculty positions in clinical research – {today:%B %Y}"),
                       sections="\n".join(sections), updated=_fmt(today), filters=filters_form(len(entries)), description=escape(desc, quote=True),
                       og=grants.og_tags(cfg, f"Academic positions in clinical research, engineering and rehabilitation · {cfg['brand_name']}",
                                         desc, "positions")).replace("</style>", grants.KF_CSS + "</style>", 1)


# ---------------------------------------------------------------- una pagina per posizione (Google Jobs)
JOB_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · {place_short} · {brand}</title>
<meta name="description" content="{description}">
{og}
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;800&display=swap" rel="stylesheet">
{jsonld}
<style>
  :root {{ --bg: {bg}; --card: #15304A; --text: #FFFFFF; --muted: {muted}; --soft: {soft}; --accent: {accent}; --teal: {teal}; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--bg); color: var(--text); font-family: Inter, system-ui, sans-serif; line-height: 1.5; }}
  .bar {{ height: 6px; background: var(--accent); }}
  main {{ max-width: 680px; margin: 0 auto; padding: 28px 16px 48px; }}
  .switch {{ display: inline-block; color: var(--text); text-decoration: none; font-size: 14px; font-weight: 600;
            border: 1px solid var(--muted); border-radius: 999px; padding: 7px 14px; margin: 0 6px 18px 0; }}
  .badge {{ display: inline-block; background: var(--accent); color: var(--bg); font-weight: 800; font-size: 13px;
           letter-spacing: .06em; padding: 6px 14px; border-radius: 999px; text-transform: uppercase; }}
  h1 {{ font-size: 28px; font-weight: 800; margin: 14px 0 8px; line-height: 1.2; }}
  .inst {{ color: var(--soft); font-size: 15px; font-weight: 600; margin: 0 0 20px; }}
  .job {{ background: var(--card); border-radius: 18px; padding: 20px; border-left: 4px solid var(--accent); }}
  dl {{ display: grid; grid-template-columns: max-content 1fr; gap: 6px 16px; margin: 0 0 16px; font-size: 15px; }}
  dt {{ color: var(--muted); font-weight: 600; }}
  dd {{ margin: 0; }}
  .summary {{ color: var(--soft); font-size: 15px; margin: 0 0 18px; }}
  .soon {{ color: var(--accent); font-weight: 800; font-size: 12px; margin-left: 6px; }}
  .btns {{ display: flex; flex-wrap: wrap; gap: 8px; }}
  a.btn {{ background: var(--accent); color: var(--bg); text-decoration: none; font-weight: 800; font-size: 15px;
           padding: 11px 18px; border-radius: 12px; }}
  a.btn:focus-visible, .switch:focus-visible {{ outline: 3px solid var(--text); outline-offset: 2px; }}
  footer {{ color: var(--muted); font-size: 13px; margin-top: 30px; }}
  footer a {{ color: var(--teal); }}
</style>
</head>
<body>
<div class="bar"></div>
<main>
  <a class="switch" href="../positions.html">&larr; All academic positions</a><a class="switch" href="../index.html">Home</a><a class="switch" href="../calls.html">Funding calls &rarr;</a><a class="switch" href="../trials.html">Find your trial &rarr;</a><a class="switch" href="../methodology.html">Design, Reporting &amp; Appraisal &rarr;</a><a class="switch" href="../science.html">Latest Science &rarr;</a><a class="switch" href="../rss.html">RSS &rarr;</a><br>
  <span class="badge">{type_label}</span>
  <h1>{title}</h1>
  <p class="inst">{place}</p>
  <article class="job">
    <dl>
      <dt>Position</dt><dd>{type_label}</dd>
      <dt>Institution</dt><dd>{institution}</dd>
      <dt>Location</dt><dd>{location}</dd>
      <dt>Deadline</dt><dd>{deadline}</dd>
    </dl>
    {summary}
    <div class="btns">{share}{cal}<a class="btn" href="{url}" target="_blank" rel="noopener" title="Opens the original job advertisement in a new tab">Read the full advertisement &#8599;</a></div>
  </article>
  <footer>
    Found on {source} and checked automatically against the original advertisement on {checked}: always read the full
    advertisement before applying; the employer's page is the only official source.<br>
    <a href="../index.html">{brand}</a> · <a href="https://www.instagram.com/{ig}/">{handle} on Instagram</a>
  </footer>
</main>
</body>
</html>
"""


def job_slug(k, v):
    words = re.sub(r"[^a-z0-9]+", "-", unescape(v.get("title") or "position").lower()).strip("-")
    return f"{words[:60].rstrip('-')}-{k.split('-')[-1][:8]}"


# Paese in codice ISO 3166-1 alpha-2, il formato che Google for Jobs legge con certezza
ISO_COUNTRY = {
    "united kingdom": "GB", "uk": "GB", "hong kong": "HK", "united states": "US", "usa": "US", "sweden": "SE",
    "china": "CN", "australia": "AU", "united arab emirates": "AE", "italy": "IT", "finland": "FI", "morocco": "MA",
    "vietnam": "VN", "denmark": "DK", "switzerland": "CH", "austria": "AT", "germany": "DE", "greece": "GR",
    "ireland": "IE", "czech republic": "CZ", "czechia": "CZ", "canada": "CA", "belgium": "BE", "japan": "JP",
    "cyprus": "CY", "singapore": "SG", "india": "IN", "luxembourg": "LU", "trinidad and tobago": "TT", "taiwan": "TW",
    "botswana": "BW", "new zealand": "NZ", "france": "FR", "spain": "ES", "portugal": "PT", "netherlands": "NL",
    "norway": "NO", "poland": "PL", "israel": "IL", "south korea": "KR", "korea": "KR", "brazil": "BR",
    "south africa": "ZA", "saudi arabia": "SA", "qatar": "QA", "macau": "MO", "macao": "MO", "estonia": "EE",
    "iceland": "IS", "hungary": "HU", "slovenia": "SI", "croatia": "HR", "malta": "MT", "chile": "CL",
    "mexico": "MX", "argentina": "AR", "colombia": "CO", "peru": "PE", "kenya": "KE", "nigeria": "NG", "egypt": "EG",
    "turkey": "TR", "malaysia": "MY", "thailand": "TH", "indonesia": "ID", "philippines": "PH", "pakistan": "PK",
}


def job_jsonld(k, v, d):
    """Dati strutturati JobPosting (schema.org) letti da Google per Google Jobs; None se mancano i campi obbligatori."""
    if not (v.get("title") and v.get("institution") and v.get("country") and v.get("summary")):
        return None
    country = ISO_COUNTRY.get(v["country"].strip().lower(), v["country"])
    if country.lower() in ("worldwide", "multiple countries", "various", "remote"):
        return None                        # Google vuole un paese preciso: meglio nessun dato che un dato rifiutato
    address = {"@type": "PostalAddress", "addressCountry": country}
    if v.get("city"):
        address["addressLocality"] = v["city"]
    for key, field in (("region", "addressRegion"), ("postal_code", "postalCode"), ("street_address", "streetAddress")):
        if v.get(key):                     # solo se scritti nell'annuncio
            address[field] = v[key]
    data = {
        "@context": "https://schema.org/",
        "@type": "JobPosting",
        "title": v["title"],
        "description": f"<p>{escape(v['summary'])}</p><p>Position type: {escape(TYPES.get(v.get('type'), 'Academic position'))}.</p>"
                       f"<p>Read the full advertisement and apply at: {escape(v['url'])}</p>",
        "datePosted": v.get("first_seen") or v.get("checked"),
        "employmentType": "OTHER" if v.get("type") == "phd" else "FULL_TIME",
        "hiringOrganization": {"@type": "Organization", "name": v["institution"]},
        "jobLocation": {"@type": "Place", "address": address},
        "identifier": {"@type": "PropertyValue", "name": v["institution"], "value": k},
        "directApply": False,
    }
    if d:
        data["validThrough"] = f"{d.isoformat()}T23:59:59"
    elif _date(data["datePosted"]):      # senza scadenza: l'annuncio resta sul sito UNDATED_DAYS giorni, poi sparisce
        data["validThrough"] = f"{(_date(data['datePosted']) + timedelta(days=UNDATED_DAYS)).isoformat()}T23:59:59"
    sal = v.get("salary")
    if sal:                                 # solo se lo stipendio è scritto nell'annuncio
        value = {"@type": "QuantitativeValue", "unitText": sal["unit"]}
        if sal.get("max") and sal["max"] != sal["min"]:
            value.update(minValue=sal["min"], maxValue=sal["max"])
        else:
            value["value"] = sal["min"]
        data["baseSalary"] = {"@type": "MonetaryAmount", "currency": sal["currency"], "value": value}
    if v.get("type") == "phd":
        data["educationRequirements"] = {"@type": "EducationalOccupationalCredential", "credentialCategory": "postgraduate degree"}
    text = json.dumps(data, ensure_ascii=False, indent=1).replace("</", "<\\/")
    return f'<script type="application/ld+json">\n{text}\n</script>'


def job_pages(archive, cfg, today=None):
    """{nome file: html} con una pagina per ogni posizione aperta in pagina."""
    today = today or date.today()
    c = grants.site_palette(cfg)
    out = {}
    for k, v, d in active(archive, today):
        slug = job_slug(k, v)
        title = v["title"]
        loc = ", ".join(x for x in (v.get("city"), v.get("country")) if x) or "see advertisement"
        place = ", ".join(x for x in (v.get("institution"), loc if loc != "see advertisement" else "") if x)
        if d:
            deadline = _fmt(d)
        else:
            deadline = "see advertisement"
        summary = v.get("summary") or ""
        desc = (summary[:150].rsplit(" ", 1)[0] + "…") if len(summary) > 155 else summary or f"{title} at {place}"
        share_title = f"{title} – {v.get('institution') or 'academic position'}" + (f" (deadline {_fmt(d)})" if d else "")
        out[slug + ".html"] = JOB_PAGE.format(
            title=escape(title), place_short=escape(v.get("institution") or loc), brand=escape(cfg["brand_name"]),
            description=escape(desc, quote=True),
            og=grants.og_tags(cfg, f"{title} · {v.get('institution') or loc}", desc, "jobs/" + slug),
            jsonld=job_jsonld(k, v, d) or "", bg=c["background"], muted=c["muted"], soft=c["muted_text"], teal=c["accent"],
            accent=grants.site_accent(cfg, "positions"), type_label=escape(TYPES.get(v.get("type"), "Academic position")),
            place=escape(place), institution=escape(v.get("institution") or "see advertisement"), location=escape(loc),
            deadline=deadline, summary=f'<p class="summary">{escape(summary)}</p>' if summary else "",
            share=grants.share_button(grants.site_url(cfg, "jobs/" + slug), share_title),
            cal=grants.calendar_button(d, title, v["url"], v.get("institution") or ""),
            url=escape(v["url"], quote=True), source=escape(re.sub(r"\s+[–-]\s+.*$", "", v.get("source") or "an academic job portal")),
            checked=_fmt(_date(v.get("checked")) or today), ig=cfg["handle"].lstrip("@"), handle=escape(cfg["handle"]))
    return out


def positions_feed(archive, cfg, today=None):
    """Feed delle posizioni aperte in pagina, dalle più recenti."""
    today = today or date.today()
    items = []
    for k, v, d in active(archive, today):
        place = ", ".join(x for x in (v.get("institution"), v.get("city"), v.get("country")) if x)
        desc = " ".join(x for x in (f"{TYPES.get(v.get('type'), 'Academic position')} – {place}.", v.get("summary"),
                                     f"Deadline: {_fmt(d)}." if d else "Deadline: see the advertisement.",
                                     f"Advertisement: {v['url']}") if x)
        items.append((v["title"], grants.site_url(cfg, "jobs/" + job_slug(k, v)), desc, _date(v.get("first_seen")), k))
    items.sort(key=lambda it: it[3] or date.min, reverse=True)
    return grants.rss(cfg, f"{cfg['brand_name']} – academic positions",
                      "Open PhD, post-doc and faculty positions in clinical research, clinical engineering and rehabilitation.",
                      "feed-positions.xml", items[:100])


# ---------------------------------------------------------------- post settimanale
def weekly_post(archive, posted, cfg, today=None):
    """Carosello con 4-6 posizioni mai pubblicate, varie per tipo e Paese, con almeno 10 giorni prima della scadenza."""
    today = today or date.today()
    done = {pid for p in posted if p.get("kind") == "positions" for pid in p.get("position_ids", [])}
    done_jobs = [archive[pid] for pid in done if pid in archive]
    pool = [(k, v, d) for k, v, d in active(archive, today)
            if k not in done and not any(_same_job(v, j) for j in done_jobs)       # mai la stessa posizione due volte
            and (d is None or d >= today + timedelta(days=int(cfg.get("positions_min_days_left", 10))))]
    rel = {"high": 0, "medium": 1}
    pool.sort(key=lambda e: (rel[e[1]["relevance"]], e[2] is None, e[2] or date.max))
    picked, used_types, used_countries = [], {}, {}
    for e in pool:   # varietà: al massimo 3 per tipo e 2 per Paese
        t, ctry = e[1]["type"], e[1].get("country", "")
        if used_types.get(t, 0) >= 3 or used_countries.get(ctry, 0) >= 2:
            continue
        picked.append(e)
        used_types[t] = used_types.get(t, 0) + 1
        used_countries[ctry] = used_countries.get(ctry, 0) + 1
        if len(picked) == int(cfg.get("positions_per_post", 6)):
            break
    if len(picked) < int(cfg.get("positions_min_per_post", 3)):
        return None
    week = f"{today.day} {today.strftime('%b %Y')}"
    jobs = [{"type": TYPES[v["type"]], "title": v["title"], "institution": v.get("institution", ""),
             "topic": v.get("topic", ""), "ssd": v.get("ssd", ""), "duration": v.get("duration", ""),
             "area_label": AREA_LABEL.get(v.get("area"), ""),
             "place": ", ".join(x for x in (v.get("city"), v.get("country")) if x),
             "deadline": _fmt(d) if d else "See advertisement", "summary": v.get("summary", ""), "url": v["url"]}
            for k, v, d in picked]
    lines = "\n".join(f"• {j['type']} – {j['title']} ({j['institution']}{', ' + j['place'] if j['place'] else ''}). "
                      f"Deadline: {j['deadline']}. {j['url']}" for j in jobs)
    caption = (f"New academic positions in clinical research, engineering and rehabilitation – week of {week}.\n\n{lines}\n\n"
               "All open positions, by type and region: link in bio.\n"
               "Positions are collected and checked automatically: always read the full advertisement before applying.\n"
               "Know someone who should apply? Share this post with them.")
    return {
        "id": f"positions-{today.isoformat()}", "kind": "positions",
        "position_ids": [k for k, v, d in picked],
        "title": "Academic positions for clinical researchers",       # copertina: chiaro a chi è rivolto (9/11)
        "title_highlight": "clinical researchers",
        "category": "Academic positions", "week": week, "jobs": jobs, "slides": [],
        "closing_cta": ("Read the full advertisement before applying", "All positions: link in bio"),
        "caption": caption, "hashtags": ["#AcademicJobs", "#PhDPosition", "#Postdoc", "#FacultyJobs",
                                         "#RehabilitationResearch", "#Physiotherapy", "#Neurorehabilitation"],
        "source": "Academic positions",
    }
