"""Riscrittura con Sonnet della coda di metodologia (Design, Reporting & Appraisal) — SOLO ANTEPRIMA.

1. Piano (una chiamata a Sonnet): per ogni tema in coda decide se tenerlo o toglierlo perché ripete un post già
   pubblicato o un altro tema in coda, e scrive per ogni tema tenuto l'angolo preciso (un messaggio, senza doppioni).
2. Per ogni file di origine (Drive) Sonnet riscrive i post sui temi tenuti, con lo stesso generatore e la stessa
   rifinitura dei post nuovi (content.generate_posts), leggendo il testo della fonte.
3. Scrive queue_sonnet.json (post nuovi) e queue_sonnet_report.json (temi tolti, errori, consumo, spesa).

queue.json NON si tocca: i post nuovi entrano in coda solo dopo l'approvazione di Stefano (tools/sonnet_swap.py).
Solo Sonnet: niente ripiego su Gemini (se Sonnet non risponde, quel file resta com'è e lo dice il resoconto)."""
import json
import os
import sys
import uuid
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("AI_PAID_BUDGET", os.environ.get("REWRITE_BUDGET") or "8")   # tetto di spesa di questo giro
import content  # noqa: E402
import bot      # noqa: E402

SONNET = next((m for m in content.PAID.get("writing", []) if "claude" in m), "anthropic/claude-sonnet-5.5")
for task in content.SCIENCE_TASKS | {"piano riscrittura"}:
    content.ROUTE_OVERRIDES[task] = [f"paid:{SONNET}"]

PLAN_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"index": {"type": "integer"}, "keep": {"type": "boolean"},
                       "theme": {"type": "string"}, "reason": {"type": "string"}},
        "required": ["index", "keep", "theme", "reason"]}}},
    "required": ["items"],
}

PLAN_PROMPT = """You are the editor of "Clinical Research Chaos", an Instagram account that teaches clinical research
methodology (design, bias, measurement, statistics, reporting, appraisal) to clinicians and early-career researchers.

A queue of post topics was drafted weeks ago. It will be rewritten from scratch from the same source documents. Before
rewriting, decide which topics to keep and give each kept topic one precise angle.

A) POSTS ALREADY PUBLISHED (title — take-home message):
{published}

B) QUEUED TOPICS (index | source document | title — take-home message):
{queued}

For EVERY queued index:
- keep = false if its central message substantially repeats a published post, or another queued topic that you keep
  (then keep the stronger, more useful one). A different, deeper aspect of the same subject is NOT a repeat: keep it,
  and make the angle explicitly different from what was published.
- theme: for kept topics, ONE sentence stating the single methodological message the rewritten post must teach,
  phrased so it does not overlap with published posts or with other kept topics. For dropped topics, repeat the title.
- reason: one short sentence (for dropped topics: which post it repeats)."""


def published_list(posted):
    meth = {}
    try:
        m = json.loads((ROOT / "methodology.json").read_text(encoding="utf-8"))
        meth = {x.get("id"): x for x in (m if isinstance(m, list) else m.values())}
    except (OSError, ValueError):
        pass
    out = []
    for p in posted:
        if p.get("kind") in ("grant", "positions", "reel", "announcement"):
            continue
        take = (meth.get(p.get("id")) or {}).get("takeaway") or ""
        out.append(f"- {p['title']}" + (f" — {take}" if take else ""))
    return out


def main():
    queue = json.loads((ROOT / "queue.json").read_text(encoding="utf-8"))
    posted = json.loads((ROOT / "posted_log.json").read_text(encoding="utf-8"))
    sources = json.loads((ROOT / "sources_log.json").read_text(encoding="utf-8"))
    brand = bot.CONFIG["brand_name"]
    published = published_list(posted)
    queued = [f"{i} | {q['source']} | {q['title']} — {q.get('takeaway', '')}" for i, q in enumerate(queue)]

    print(f"Sonnet: {SONNET} | {len(queue)} temi in coda, {len(published)} post già pubblicati")
    plan = content.gemini_json([{"text": PLAN_PROMPT.format(published="\n".join(published),
                                                            queued="\n".join(queued))}],
                               PLAN_SCHEMA, 0.2, task="piano riscrittura")
    by_index = {it["index"]: it for it in plan.get("items", []) if isinstance(it.get("index"), int)}
    kept, dropped = defaultdict(list), []
    for i, q in enumerate(queue):
        it = by_index.get(i) or {"keep": True, "theme": q["title"], "reason": "non valutato nel piano: tenuto"}
        if it.get("keep"):
            kept[q["source"]].append((i, it["theme"].strip()))
        else:
            dropped.append({"index": i, "id": q["id"], "title": q["title"], "source": q["source"],
                            "reason": it.get("reason", "")})
    print(f"Piano: {sum(len(v) for v in kept.values())} temi tenuti, {len(dropped)} tolti")
    for d in dropped:
        print(f"  tolto: {d['title']} — {d['reason']}")

    drive = bot.drive_service()
    all_themes = [t for v in kept.values() for _, t in v]
    new_posts, errors = [], []
    for name, items in kept.items():
        entry = next((x for x in reversed(sources) if x.get("name") == name and x.get("drive_id")), None)
        themes = [t for _, t in items]
        old_ids = [queue[i]["id"] for i, _ in items]
        if not entry:
            errors.append({"source": name, "error": "file non trovato nel registro delle fonti", "kept_old": old_ids})
            continue
        print(f"\n== {name}: {len(themes)} temi")
        try:
            meta = drive.files().get(fileId=entry["drive_id"], fields="id,name,mimeType",
                                     supportsAllDrives=True).execute()
            part = content.material_part(drive, meta)
            others = [t for t in all_themes if t not in themes]
            posts = content.generate_posts(part, name, brand, max_posts=len(themes),
                                           published=[p["title"] for p in posted] + others, topics=themes)
        except Exception as e:
            print(f"  ERRORE: {str(e)[:300]}")
            errors.append({"source": name, "error": str(e)[:500], "kept_old": old_ids})
            if "tetto" in str(e) or "402" in str(e):
                print("Budget di Sonnet finito: mi fermo qui, il resto della coda resta com'è.")
                break
            continue
        for p in posts:
            p.update({"id": uuid.uuid4().hex[:8], "source": name, "writer": SONNET, "replaces": old_ids})
            print(f"  + {p['title']}")
        if len(posts) < len(themes):
            print(f"  ({len(themes) - len(posts)} temi non sostenuti dalla fonte: non riscritti)")
        new_posts.extend(posts)

    usage = {f"{k}": {kk: v.get(kk) for kk in ("richieste", "ingresso", "uscita", "costo_usd")}
             for k, v in content.USAGE.items()}
    spent = round(sum(float(v.get("costo_usd") or 0) for v in content.USAGE.values()), 3)
    not_sonnet = sorted({k for k in content.USAGE if "claude" not in k})
    (ROOT / "queue_sonnet.json").write_text(json.dumps(new_posts, ensure_ascii=False, indent=1), encoding="utf-8")
    (ROOT / "queue_sonnet_report.json").write_text(json.dumps(
        {"model": SONNET, "old_queue": len(queue), "new_posts": len(new_posts), "dropped": dropped,
         "plan": [{"index": i, **by_index.get(i, {})} for i in range(len(queue))], "errors": errors,
         "spent_usd": spent, "non_sonnet_calls": not_sonnet, "usage": usage},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nFatto: {len(new_posts)} post riscritti, {len(dropped)} temi tolti, {len(errors)} errori, spesa {spent} $")
    if not_sonnet:
        print(f"::warning::chiamate non fatte da Sonnet: {not_sonnet}")


if __name__ == "__main__":
    main()
