#!/usr/bin/env python3
"""Add a static "Related posts" / "Powiązane artykuły" section to every blog post.

Picks up to N posts in the same language by shared topic words (title, slug,
category, description). Related posts are chosen on the English version of each
post and mirrored to its Polish translation (via hreflang), so both languages
show the same related articles.

Idempotent: the section is wrapped in marker comments and replaced on re-run.
Usage: python3 add_related_posts.py [--count 4]
"""
from __future__ import annotations

import argparse
import html
import math
import re
from collections import Counter
from pathlib import Path

BLOG = Path(__file__).resolve().parent / "blog"
START = "<!-- related-posts:start -->"
END = "<!-- related-posts:end -->"
HUBS = {"index.html", "index-pl.html"}

STOP = set("""a an the and or of to in on for with from by at as is are was were be been it its this that
what which who whom how why when where than then not no can could do does did more most less
same other into over under about after before between through their there they them we our you your
vs versus biokineticum research study studies paper results say says says tell tells one two three
actually really still even also only just up out off all any each every some such very""".split())

# Curated overrides (EN slug -> EN slugs) for posts where pure word overlap picks weak matches.
MANUAL = {
    "body-control-collision-vertical-obstacle-age": ["falls-extreme-situation-mental-disorders", "knee-strength-balance-vision", "postural-stability-semi-open-prisoners", "markerless-telerehabilitation-rom"],
    "falls-extreme-situation-mental-disorders": ["body-control-collision-vertical-obstacle-age", "postural-stability-semi-open-prisoners", "prison-psych-profiles-addiction", "knee-strength-balance-vision"],
    "icf-disability-support-benefit-poland": ["paralympic-karate-rule-defining", "kinesiology-taping-facial-nerve", "myofascial-trigger-points-healthcare", "evidence-based-telerehabilitation"],
    "physiosim-clinical-simulator": ["kinesiology-analyzer-lab-reports", "medgemma-local-ai-lab-dashboard", "evidence-based-telerehabilitation", "markerless-telerehabilitation-rom"],
    "repeated-thermal-stress-sauna-young-men": ["knee-strength-balance-vision", "boxing-body-size-force", "sense-of-coherence-healthy-behavior-tkd", "covid-anxiety-prohealth-male-students"],
    "kinesiology-taping-facial-nerve": ["myofascial-trigger-points-healthcare", "evidence-based-telerehabilitation", "markerless-telerehabilitation-rom", "icf-disability-support-benefit-poland"],
    "paralympic-karate-rule-defining": ["karate-preschool-girls-school-readiness", "icf-disability-support-benefit-poland", "martial-arts-bibliotherapy-aggression", "judo-agonology-mental-health-public-health"],
    "prison-psych-profiles-addiction": ["postural-stability-semi-open-prisoners", "covid-anxiety-prohealth-male-students", "falls-extreme-situation-mental-disorders", "covid-anxiety-social-support-diet-students"],
    "judo-flexibility-tests-validity-usability": ["judo-agonology-mental-health-public-health", "qaswt-shime-waza-validation", "fair-play-questionnaire-ukraine-validation", "karate-preschool-girls-school-readiness"],
    "kinesiology-analyzer-lab-reports": ["medgemma-local-ai-lab-dashboard", "imu-strike-diagnostics", "physiosim-clinical-simulator", "markerless-telerehabilitation-rom"],
    "qaswt-shime-waza-validation": ["judo-flexibility-tests-validity-usability", "judo-agonology-mental-health-public-health", "fair-play-questionnaire-ukraine-validation", "karate-preschool-girls-school-readiness"],
    "imu-strike-diagnostics": ["imu-tkd-forms-diagnosis", "markerless-telerehabilitation-rom", "kinesiology-analyzer-lab-reports", "effective-distance-punch-impact"],
    "myofascial-trigger-points-healthcare": ["kinesiology-taping-facial-nerve", "evidence-based-telerehabilitation", "icf-disability-support-benefit-poland", "markerless-telerehabilitation-rom"],
    "martial-arts-bibliotherapy-aggression": ["judo-agonology-mental-health-public-health", "kicking-force-aggression-sex-age", "karate-preschool-girls-school-readiness", "paralympic-karate-rule-defining"],
    "handgrip-strength-cardiac-rehabilitation-mi": ["knee-strength-balance-vision", "repeated-thermal-stress-sauna-young-men", "kinesiology-taping-facial-nerve", "myofascial-trigger-points-healthcare"],
    "knee-strength-balance-vision": ["postural-stability-semi-open-prisoners", "markerless-telerehabilitation-rom", "body-control-collision-vertical-obstacle-age", "repeated-thermal-stress-sauna-young-men"],
}


def meta(s: str, pattern: str) -> str:
    m = re.search(pattern, s, re.S)
    return html.unescape(m.group(1)).strip() if m else ""


def load_posts():
    posts = {}
    for p in sorted(BLOG.glob("*.html")):
        if p.name in HUBS:
            continue
        s = p.read_text(encoding="utf-8")
        lang = meta(s, r'<html lang="(\w+)"')
        alt = {}
        for lg in ("en", "pl"):
            alt[lg] = meta(s, r'hreflang="%s" href="https://biokineticum\.com/blog/([^"]*)"' % lg)
        posts[p.name] = {
            "file": p,
            "lang": lang,
            "alt": alt,
            "title": meta(s, r"<h1[^>]*>(.*?)</h1>") or meta(s, r"<title>(.*?)</title>"),
            "category": meta(s, r'class="category">([^<]*)'),
            "desc": meta(s, r'<meta name="description" content="([^"]*)"'),
            "date": meta(s, r'property="article:published_time" content="([^"]*)"'),
            "keywords": meta(s, r'<meta name="keywords" content="([^"]*)"'),
            "html": s,
        }
    return posts


def stem(w: str) -> str:
    for suf in ("ing", "ies", "es", "ed", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def tokens(post) -> Counter:
    c = Counter()
    slug = post["file"].stem.replace("-", " ")
    fields = [(slug, 3), (post["title"], 3), (post["category"], 2), (post["keywords"], 2), (post["desc"], 1)]
    for text, w in fields:
        for word in re.findall(r"[a-z0-9]+", text.lower().replace("taekwon-do", "tkd")):
            if word in STOP or len(word) < 3 or word.isdigit():
                continue
            c[stem(word)] += w
    return c


def body_text(s: str) -> str:
    m = re.search(r'<article class="article-body">(.*?)</article>', s, re.S)
    if not m:
        return ""
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", m.group(1), flags=re.S)
    t = re.sub(r"<[^>]+>", " ", t)
    return html.unescape(t)


def rank(posts, count, manual=None):
    en = {n: p for n, p in posts.items() if p["lang"] == "en"}
    toks = {}
    for n, p in en.items():
        c = tokens(p)
        for w in re.findall(r"[a-z0-9]+", body_text(p["html"]).lower()):
            if w in STOP or len(w) < 4 or w.isdigit():
                continue
            c[stem(w)] += 0.15
        toks[n] = c
    df = Counter(t for c in toks.values() for t in c)
    n_docs = len(en)
    idf = {t: math.log(1 + n_docs / d) for t, d in df.items()}
    vec = {n: {t: v * idf[t] for t, v in c.items()} for n, c in toks.items()}
    norm = {n: math.sqrt(sum(v * v for v in x.values())) or 1.0 for n, x in vec.items()}

    def sim(a, b):
        va, vb = vec[a], vec[b]
        return sum(va[t] * vb[t] for t in va.keys() & vb.keys()) / (norm[a] * norm[b])

    related = {}
    for a in sorted(en):
        scored = sorted(((sim(a, b), b) for b in en if b != a), key=lambda x: (-x[0], x[1]))
        # prefer candidates that share at least one topic word; fill up if needed
        picked = [b for s, b in scored if s > 0][:count]
        if len(picked) < 3:
            picked += [b for s, b in scored if b not in picked][: 3 - len(picked)]
        related[a] = picked
    names = {n[: -len(".html")]: n for n in en}
    for a, lst in MANUAL.items():
        if a in names:
            related[names[a]] = [names[x] for x in lst]
    return related


def fmt_date(d: str, lang: str) -> str:
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", d)
    if not m:
        return ""
    y, mo, da = m.groups()
    months_en = ["January", "February", "March", "April", "May", "June", "July", "August",
                 "September", "October", "November", "December"]
    months_pl = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia",
                 "września", "października", "listopada", "grudnia"]
    i = int(mo) - 1
    if lang == "pl":
        return f"Opublikowano: {int(da)} {months_pl[i]} {y}"
    return f"Published: {int(da)} {months_en[i]} {y}"


def section(lang: str, targets: list[dict]) -> str:
    heading = "Powiązane artykuły" if lang == "pl" else "Related posts"
    more = "Czytaj wpis &rarr;" if lang == "pl" else "Read the post &rarr;"
    out = [f"    {START}",
           '    <section class="related-posts container" aria-labelledby="related-posts-heading" style="max-width: 1200px; margin: 0 auto; padding: 1rem 2rem 3rem;">',
           f'        <h2 id="related-posts-heading" style="margin-bottom: 1.5rem;">{heading}</h2>',
           '        <div class="blog-grid" style="padding: 0;">']
    for t in targets:
        date = fmt_date(t["date"], lang)
        out.append('            <article class="article-card">')
        out.append('                <div class="article-card-content">')
        if date:
            out.append(f'                    <span class="article-date">{date}</span>')
        out.append(f'                    <h3 class="article-card-title"><a href="{t["file"].name}" style="color: inherit; text-decoration: none;">{html.escape(t["title"])}</a></h3>')
        out.append(f'                    <p class="article-card-excerpt">{html.escape(t["desc"])}</p>')
        out.append(f'                    <a href="{t["file"].name}" class="read-more-btn">{more}</a>')
        out.append('                </div>')
        out.append('            </article>')
    out += ['        </div>', '    </section>', f'    {END}', '']
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=4)
    args = ap.parse_args()
    posts = load_posts()
    related_en = rank(posts, args.count)
    changed = 0
    for name, p in sorted(posts.items()):
        lang = p["lang"]
        en_name = name if lang == "en" else p["alt"]["en"]
        if en_name not in related_en:
            print(f"skip (no EN pair): {name}")
            continue
        targets = []
        for r in related_en[en_name]:
            tname = r if lang == "en" else posts[r]["alt"]["pl"]
            targets.append(posts[tname])
        s = p["file"].read_text(encoding="utf-8")
        s = re.sub(r"[ \t]*" + re.escape(START) + r".*?" + re.escape(END) + r"\n?", "", s, flags=re.S)
        idx = s.find("<footer")
        if idx < 0:
            print(f"skip (no footer): {name}")
            continue
        line_start = idx
        new = s[:line_start] + section(lang, targets) + s[line_start:]
        if new != p["html"]:
            p["file"].write_text(new, encoding="utf-8")
            changed += 1
        print(f"{name}: " + ", ".join(t["file"].stem for t in targets))
    print(f"updated {changed} posts")


if __name__ == "__main__":
    main()
