#!/usr/bin/env python3
"""Build the VisCo website into _site/ and check the result.

    python build.py              build and check
    python build.py --serve      build, check, then serve on http://localhost:8000
    python build.py --external   also check that external links answer
    python build.py --indexnow   send every page to IndexNow (run after a deployment)

Settings are in site.yml, the content of each edition in data/<year>/,
headshots in photos/, page templates in templates/, and files copied as they
are (style sheet, icons, images) in static/.
"""

import argparse
import datetime as dt
import functools
import http.server
import json
import re
import shutil
import subprocess
import sys
import textwrap
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from markupsafe import Markup, escape

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "_site"

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
ZH_WEEKDAYS = "一二三四五六日"

UI = {
    "en": {"skip": "Skip to content", "nav": "Main", "updated": "Updated",
           "txt": "Call for papers as plain text", "ics": "Deadlines for your calendar",
           "og_locale": "en_US"},
    "zh-Hans": {"skip": "跳到正文", "nav": "主导航", "updated": "更新于",
                "txt": "征稿通知纯文本（英文）", "ics": "将截止日期加入日历",
                "og_locale": "zh_CN"},
}

LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")


def date_long(d):
    return f"{WEEKDAYS[d.weekday()]} {d.day} {MONTHS[d.month - 1]} {d.year}"


def date_short(d):
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def day_month(d):
    return f"{d.day} {MONTHS[d.month - 1]}"


def zh_day(d):
    return f"{d.year}年{d.month}月{d.day}日"


def zh_date(d):
    return f"{d.year}年{d.month}月{d.day}日（周{ZH_WEEKDAYS[d.weekday()]}）"


def slugify(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def initials(name):
    parts = [p for p in name.split() if not p.endswith(".")]
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def lowerfirst(text):
    """Lower-case the first letter, unless the first word is an acronym (BD-rate, JPEG)."""
    first = text.split(" ", 1)[0]
    if len(first) > 1 and first[1].isupper():
        return text
    return text[:1].lower() + text[1:]


def upperfirst(text):
    return text[:1].upper() + text[1:]


def bullet(text, width=76):
    return textwrap.fill(text, width=width, initial_indent="- ", subsequent_indent="  ",
                         break_long_words=False, break_on_hyphens=False)


def make_plain(base):
    """For plain text: [label](target) becomes 'label (address)'."""
    def plain(text):
        def repl(m):
            label, target = m.group(1), m.group(2)
            if target.startswith("page:"):
                target = f"{base}/{target[5:]}"
            return f"{label} ({target})"
        return LINK.sub(repl, text)
    return plain


def unlink(text):
    """Keep only the label of each [label](target) link."""
    return LINK.sub(lambda m: m.group(1), text or "")


def load_yaml(path):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def json_ld(data):
    text = json.dumps(data, ensure_ascii=False, indent=1)
    return Markup(text.replace("</", "<\\/"))


LOGO_COLORS = ["#ffc07a", "#f6915f", "#e0607a", "#b14f8c", "#7a4a9a", "#4a4a9e", "#2c3d8f"]


def logo_svg(css_class="brand-mark"):
    """The VisCo mark: a 4 x 4 block of transform coefficients, warmest at the
    lowest frequency (top left), in the colors of the dusk in the hero image."""
    cell, gap = 7, 1
    size = 4 * cell + 3 * gap
    rects = "".join(
        f'<rect x="{x * (cell + gap)}" y="{y * (cell + gap)}" width="{cell}" height="{cell}" '
        f'rx="1.2" fill="{LOGO_COLORS[x + y]}"/>'
        for y in range(4) for x in range(4))
    attrs = f' class="{css_class}"' if css_class else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" width="{size}" '
            f'height="{size}"{attrs} aria-hidden="true" focusable="false">{rects}</svg>')


def prepare_edition(ed, site, today):
    conf = ed["conference"]
    first, second = conf["workshop_days"]
    if ed.get("day"):
        ed["when"] = date_long(ed["day"])
        ed["when_zh"] = zh_date(ed["day"])
    else:
        ed["when"] = f"{first.day} or {second.day} {MONTHS[first.month - 1]} {first.year}"
        ed["when_zh"] = f"{first.year}年{first.month}月{first.day}日或{second.day}日"
    for item in ed["dates"]:
        if item["id"] == "workshop":
            item["date"] = ed.get("day")
        item.setdefault("time", "")
        item.setdefault("deadline", False)
        item.setdefault("final", True)
        item["past"] = bool(item["date"]) and item["date"] < today
    ed["date_by_id"] = {item["id"]: item for item in ed["dates"]}
    upcoming = [d for d in ed["dates"] if d["deadline"] and d["date"] and not d["past"]]
    ed["next_deadline"] = min(upcoming, key=lambda d: d["date"]) if upcoming else None
    ed["open_tracks"] = [t for t in ed["tracks"] if not ed["date_by_id"][t["deadline"]]["past"]]
    for person in ed["speakers"]:
        for key in ("url", "talk_title", "topic", "bio"):
            person.setdefault(key, "")
        for key in ("confirmed", "title_final", "bio_final"):
            person[key] = bool(person.get(key, False))
    ed["speaker_by_id"] = {s["id"]: s for s in ed["speakers"]}
    for person in ed["organizers"]:
        for key in ("url", "bio", "role", "country"):
            person.setdefault(key, "")
    for person in ed["speakers"] + ed["organizers"]:
        person["photo"] = f"img/people/{person['id']}.jpg" if person["id"] in site["photos"] else ""
    for item in ed["schedule"]:
        for key in ("title", "by", "note", "speaker"):
            item.setdefault(key, "")
        item.setdefault("kind", "session")
    ed["panel"].setdefault("guests", [])
    ed["panel"].setdefault("questions_form", "")
    ed["links"].setdefault("reviewer_form", "")
    ed.setdefault("reviewing", {})
    ed["reviewing"].setdefault("final", True)
    ed["reviewing"].setdefault("windows", [])
    for key in ("news", "papers", "program_committee", "sponsors", "supporters"):
        ed[key] = ed.get(key) or []
    ed["supporters_shown"] = [s for s in ed["supporters"] if s.get("confirmed")]
    ed["page_slugs"] = [p["slug"] for p in ed["pages"]
                        if not p.get("only_if") or ed.get(p["only_if"])]
    ed["current"] = ed["year"] == site["current_edition"]
    ed["home_path"] = "" if ed["current"] else f"{ed['year']}/"


PHOTO_TYPES = (".jpg", ".jpeg", ".png", ".webp")


def merge_folder(folder):
    """Read every .yml file of an edition folder into one dictionary."""
    data, origin = {}, {}
    for path in sorted(folder.glob("*.yml")):
        for key, value in load_yaml(path).items():
            if key in data:
                raise SystemExit(f"error: {key} is defined in both {origin[key]} and {path.name} "
                                 f"in {folder.relative_to(ROOT)}")
            data[key], origin[key] = value, path.name
    return data


def load_content():
    site = load_yaml(ROOT / "site.yml")
    site["base_url"] = site["base_url"].rstrip("/")
    site["root_path"] = urllib.parse.urlsplit(site["base_url"]).path.rstrip("/") + "/"
    folder = ROOT / "photos"
    site["photos"] = {p.stem: p for p in sorted(folder.iterdir())
                      if p.suffix.lower() in PHOTO_TYPES} if folder.is_dir() else {}
    # Deadlines are anywhere on Earth: a date has passed once it is over at UTC-12.
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=-12))).date()
    editions = {}
    for folder in sorted(p for p in (ROOT / "data").iterdir() if p.is_dir() and re.fullmatch(r"\d{4}", p.name)):
        ed = merge_folder(folder)
        prepare_edition(ed, site, today)
        editions[ed["year"]] = ed
    if site["current_edition"] not in editions:
        raise SystemExit(f"error: current_edition {site['current_edition']} has no folder in data/")
    resources = load_yaml(ROOT / "data" / "resources.yml")
    reading = load_yaml(ROOT / "data" / "reading_list.yml")
    counts = {}
    for group in reading.get("groups", []):
        for paper in group["papers"]:
            counts[paper["year"]] = counts.get(paper["year"], 0) + 1
    reading["counts"] = counts
    reading["total"] = sum(counts.values())
    reading.setdefault("related", {})
    reading["totals"] = {year: n + reading["related"].get(year, 0) for year, n in counts.items()}
    return site, editions, resources, reading


def collect_pages(site, editions):
    """The pages to build. The overview of the current edition is the home page;
    its copy under /<year>/ points search engines to the home page."""
    pages = []
    for year, ed in editions.items():
        for spec in ed["pages"]:
            if spec["slug"] not in ed["page_slugs"]:
                continue
            page = {"template": f"{year}/{spec['template']}", "lang": spec.get("lang", "en"),
                    "slug": spec["slug"], "edition": year, "title": spec["title"],
                    "description": spec["description"], "nav": spec.get("nav"), "copy_of": None}
            page["noindex"] = not site.get("indexing") or (
                page["lang"] == "zh-Hans" and not ed.get("zh_reviewed"))
            if spec["slug"] == "":
                pages.append({**page, "path": ed["home_path"], "nav_path": ed["home_path"]})
                if ed["current"]:
                    pages.append({**page, "path": f"{year}/", "copy_of": "", "nav_path": ""})
            else:
                path = f"{year}/{spec['slug']}/"
                pages.append({**page, "path": path, "nav_path": path})
    pages.sort(key=lambda p: p["path"] != "")
    for page in pages:
        page["listed"] = not page["noindex"] and page["copy_of"] is None
    return pages


def open_items(site, editions):
    """Things still to settle, printed at the end of each build."""
    items = []
    if not site.get("contact_email"):
        items.append("contact_email is empty in site.yml")
    if "github.io" in site["base_url"]:
        items.append(f"base_url is {site['base_url']}; change it if the series gets its own domain")
    if site["root_path"] != "/":
        items.append(f"base_url has a path ({site['root_path']}): crawlers read robots.txt only at the "
                     "root of a host, so submit sitemap.xml in Search Console and Bing by hand")
    for year, ed in editions.items():
        if not ed["links"].get("openreview"):
            items.append(f"{year}: no OpenReview link yet (links.openreview in edition.yml)")
        for item in ed["dates"]:
            if not item["final"]:
                items.append(f"{year}: shown as tentative: {item['label']} (dates.yml)")
        for person in ed["speakers"]:
            if not person["confirmed"]:
                items.append(f"{year}: {person['name']} is shown as to be confirmed")
            if not person["bio_final"]:
                items.append(f"{year}: draft biography for {person['name']}")
            if not person["talk_title"]:
                items.append(f"{year}: no talk title for {person['name']}")
            elif not person["title_final"]:
                items.append(f"{year}: talk title of {person['name']} is tentative")
        for person in ed["speakers"] + ed["organizers"]:
            if not person["photo"]:
                items.append(f"{year}: no photo for {person['name']} (photos/{person['id']}.jpg)")
        if "reviewers" in ed["page_slugs"]:
            if not ed["links"]["reviewer_form"]:
                items.append(f"{year}: no reviewer form yet (links.reviewer_form in edition.yml)")
            if not ed["reviewing"]["final"]:
                items.append(f"{year}: review windows shown as tentative (reviewing.final in call.yml)")
        if not ed["panel"]["guests"]:
            items.append(f"{year}: vision-side panelist not announced")
        if not ed["program_committee"]:
            items.append(f"{year}: program committee not listed")
        for supporter in ed["supporters"]:
            if not supporter.get("confirmed"):
                items.append(f"{year}: hidden until confirmed in writing: {supporter['name']}")
        if not ed["special_issue"].get("announce"):
            items.append(f"{year}: special issue not announced (special_issue.announce)")
        if "zh" in ed["page_slugs"] and not ed.get("zh_reviewed"):
            items.append(f"{year}: Chinese page not yet proofread, so it carries noindex (zh_reviewed)")
        if not ed.get("day"):
            items.append(f"{year}: workshop day not assigned, so the Event structured data is left out")
        elif "tentative" in ed.get("schedule_note", "").lower():
            items.append(f"{year}: day assigned but schedule_note still calls the times tentative")
    if not any((site.get("verification") or {}).values()):
        items.append("no search engine verification code set (site.yml, verification)")
    if not site.get("indexnow_key"):
        items.append("no IndexNow key set (site.yml, indexnow_key)")
    return items


def reviewing_problems(editions):
    """Each review window must open after its deadline and close before its decisions."""
    problems = []
    for year, ed in editions.items():
        dates = ed["date_by_id"]
        tracks = {t["id"]: t for t in ed["tracks"]}
        for w in ed["reviewing"]["windows"]:
            track = tracks.get(w["track"], {})
            deadline = dates.get(track.get("deadline"), {}).get("date")
            decisions = dates.get(track.get("decisions"), {}).get("date")
            if not deadline or not decisions:
                problems.append(f"{year}: review window for an unknown track: {w['track']}")
            elif not deadline < w["start"] <= w["end"] < decisions:
                problems.append(f"{year}: review window {w['start']} to {w['end']} for {w['track']} "
                                f"must fall between {deadline} and {decisions}")
    return problems


def place(ed, room=True):
    conf = ed["conference"]
    return {
        "@type": "Place",
        "name": ", ".join(x for x in (ed.get("room") if room else None, conf["name"], conf["city"]) if x),
        "address": {"@type": "PostalAddress", "addressLocality": conf["city"],
                    "addressRegion": conf["region"], "addressCountry": conf["country_code"]},
    }


def event_ld(site, ed, image):
    day = ed.get("day")
    if not day:
        return None
    conf = ed["conference"]
    tz = conf["timezone_offset"]
    start = f"{day.isoformat()}T{ed['start_time']}:00{tz}" if ed.get("start_time") else day.isoformat()
    end = f"{day.isoformat()}T{ed['end_time']}:00{tz}" if ed.get("end_time") else day.isoformat()
    return {
        "@context": "https://schema.org",
        "@type": "Event",
        "name": f"{ed['acronym']} {ed['year']}: {ed['title']}",
        "description": unlink(ed["abstract"]),
        "startDate": start,
        "endDate": end,
        "eventStatus": "https://schema.org/EventScheduled",
        "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
        "location": place(ed),
        "image": [image],
        "url": f"{site['base_url']}/{ed['home_path']}",
        "inLanguage": "en",
        "organizer": [{"@type": "Person", "name": o["name"], "url": o["url"]}
                      for o in ed["organizers"]],
        "performer": [{"@type": "Person", "name": s["name"],
                       "affiliation": {"@type": "Organization", "name": unlink(s["affiliation"])}}
                      for s in ed["speakers"] if s["confirmed"]],
        "superEvent": {
            "@type": "Event", "name": conf["full_name"], "url": conf["url"],
            "startDate": conf["workshop_days"][0].isoformat(),
            "endDate": conf["main_conference"][1].isoformat(),
            "location": place(ed, room=False),
        },
    }


def breadcrumb_ld(site, ed, page):
    base = site["base_url"]
    if ed["current"]:
        trail = [(f"VisCo {ed['year']}", f"{base}/")]
    else:
        trail = [("VisCo", f"{base}/"), (f"VisCo {ed['year']}", f"{base}/{ed['year']}/")]
    if page["slug"]:
        trail.append((page["nav"] or page["title"], f"{base}/{page['path']}"))
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": name, "item": url}
                            for i, (name, url) in enumerate(trail)],
    }


def faq_ld(ed):
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [{"@type": "Question", "name": item["q"],
                        "acceptedAnswer": {"@type": "Answer", "text": unlink(item["a"])}}
                       for item in ed["faq"]],
    }


def website_ld(site):
    return {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": "VisCo",
        "alternateName": "Visual Coding for 3D, Perception, and Machines",
        "url": f"{site['base_url']}/",
        "description": " ".join(site["description"].split()),
        "inLanguage": "en",
    }


def make_url(prefix):
    def url(target=""):
        if target.startswith(("http://", "https://", "mailto:", "#")):
            return target
        return (prefix + target) or "./"
    return url


def make_inline(url):
    """Escape a text and turn [label](target) into links; page:x/ targets are local."""
    def inline(text):
        if not text:
            return Markup("")
        out, pos = [], 0
        for m in LINK.finditer(text):
            out.append(escape(text[pos:m.start()]))
            label, target = m.group(1), m.group(2)
            href = url(target[5:]) if target.startswith("page:") else target
            out.append(Markup('<a href="{}">{}</a>').format(href, label))
            pos = m.end()
        out.append(escape(text[pos:]))
        return Markup("").join(out)
    return inline


def make_date_helpers(ed):
    def resolve(x):
        if isinstance(x, str):
            return ed["date_by_id"][x]["date"]
        return x
    return {
        "date_long": lambda x: date_long(resolve(x)),
        "date_short": lambda x: date_short(resolve(x)),
        "day_month": lambda x: day_month(resolve(x)),
        "zh_date": lambda x: zh_date(resolve(x)),
        # " (tentative)", or "暂定" with zh=True, while the date is not final
        "tentative": lambda x, zh=False: "" if ed["date_by_id"][x]["final"] else ("暂定" if zh else " (tentative)"),
    }


def git_date(*paths):
    """Date of the last commit that touched the given paths, or None outside git."""
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%cs", "--", *paths], cwd=ROOT,
                             capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    value = out.stdout.strip()
    return dt.date.fromisoformat(value) if out.returncode == 0 and value else None


def page_context(site, editions, page, pages, resources, reading, prefix):
    ed = editions[page["edition"]]
    url = make_url(prefix)
    helpers = make_date_helpers(ed)
    base = site["base_url"]
    image_file = f"img/og-{ed['year']}.jpg"
    image = f"{base}/{image_file}" if (ROOT / "static" / image_file).exists() else ""
    hero = f"img/hero-{ed['year']}"
    nav = []
    for spec in ed["pages"]:
        if spec.get("nav") and spec["slug"] in ed["page_slugs"]:
            path = ed["home_path"] if spec["slug"] == "" else f"{ed['year']}/{spec['slug']}/"
            nav.append({"path": path, "label": spec["nav"], "lang": spec.get("lang")})
    updated = site["updated"]
    return {
        "site": site, "ed": ed, "editions": editions, "page": page, "pages": pages,
        "nav": nav, "url": url, "inline": make_inline(url), "image": image,
        "hero": {"jpg": f"{hero}-1200.jpg", "webp": f"{hero}-1200.webp", "webp2x": f"{hero}-2400.webp",
                 "splats": f"{hero}-splats.bin" if (ROOT / "static" / f"{hero}-splats.bin").exists() else None}
        if (ROOT / "static" / f"{hero}-1200.jpg").exists() else None,
        "resources": resources, "reading": reading, "t": UI[page["lang"]],
        "logo_svg": Markup(logo_svg()),
        "build_date": (zh_day if page["lang"] == "zh-Hans" else date_short)(updated),
        "initials": initials, "slugify": slugify,
        "verification": [(name, code) for name, code in (
            ("google-site-verification", site["verification"].get("google")),
            ("msvalidate.01", site["verification"].get("bing")),
            ("baidu-site-verification", site["verification"].get("baidu")),
            ("yandex-verification", site["verification"].get("yandex"))) if code],
        **helpers,
    }


def render_text(env, text, ctx):
    return " ".join(env.from_string(text).render(ctx).split())


def build_pages(env, site, editions, pages, resources, reading):
    base = site["base_url"]
    for page in pages:
        prefix = "../" * page["path"].count("/")
        ctx = page_context(site, editions, page, pages, resources, reading, prefix)
        ed = ctx["ed"]
        page["title"] = render_text(env, page["title"], ctx)
        page["description"] = render_text(env, page["description"], ctx)
        page["canonical"] = f"{base}/{page['path'] if page['copy_of'] is None else page['copy_of']}"
        page["image"] = ctx["image"]
        page["image_alt"] = f"VisCo {ed['year']}: {ed['title']}, {ed['conference']['name']} workshop"
        page["alternates"] = []
        zh_page = next((p for p in pages if p["edition"] == ed["year"] and p["slug"] == "zh"), None)
        if page["slug"] in ("", "zh") and zh_page and zh_page["listed"]:
            en = f"{base}/{ed['home_path']}"
            zh = f"{base}/{zh_page['path']}"
            page["alternates"] = [{"hreflang": "en", "href": en},
                                  {"hreflang": "zh-Hans", "href": zh},
                                  {"hreflang": "x-default", "href": en}]
        ld = []
        if page["slug"] == "":
            if page["path"] == "":
                ld.append(website_ld(site))
            event = event_ld(site, ed, ctx["image"])
            if event:
                ld.append(event)
        else:
            ld.append(breadcrumb_ld(site, ed, page))
            if page["slug"] == "faq":
                ld.append(faq_ld(ed))
        page["jsonld"] = [json_ld(block) for block in ld]
        html = env.get_template(page["template"]).render(ctx)
        target = OUT / page["path"] / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html, encoding="utf-8")


def ics_escape(text):
    return (text.replace("\\", "\\\\").replace(";", "\\;")
            .replace(",", "\\,").replace("\n", "\\n"))


def ics_fold(line):
    out, chunk = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        limit = 75 if not out else 74
        if len(chunk) + len(b) > limit:
            out.append(chunk.decode("utf-8"))
            chunk = b""
        chunk += b
    out.append(chunk.decode("utf-8"))
    return "\r\n ".join(out)


def utc_stamp(day, time, offset):
    """Local date, "HH:MM" and "+HH:MM" offset to an iCalendar UTC time."""
    local = dt.datetime.fromisoformat(f"{day.isoformat()}T{time}:00{offset}")
    return local.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def calendar(site, ed):
    host = urllib.parse.urlsplit(site["base_url"]).netloc
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    cfp = f"{site['base_url']}/{ed['year']}/call-for-papers/"
    program = f"{site['base_url']}/{ed['year']}/program/"
    conf = ed["conference"]
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//VisCo//Workshop dates//EN",
             "CALSCALE:GREGORIAN", "METHOD:PUBLISH", f"X-WR-CALNAME:VisCo {ed['year']}"]
    for item in ed["dates"]:
        day = item["date"]
        if not day:
            continue
        summary = f"VisCo {ed['year']}: {item['label']}"
        if item["time"]:
            summary += f" ({item['time']})"
        if not item["final"]:
            summary += ", tentative"
        timed = item["id"] == "workshop" and ed.get("start_time") and ed.get("end_time")
        if timed:
            offset = conf["timezone_offset"]
            span = [f"DTSTART:{utc_stamp(day, ed['start_time'], offset)}",
                    f"DTEND:{utc_stamp(day, ed['end_time'], offset)}"]
        else:
            span = [f"DTSTART;VALUE=DATE:{day:%Y%m%d}",
                    f"DTEND;VALUE=DATE:{day + dt.timedelta(days=1):%Y%m%d}"]
        link = program if item["id"] == "workshop" else cfp
        lines += ["BEGIN:VEVENT", f"UID:visco-{ed['year']}-{item['id']}@{host}",
                  f"DTSTAMP:{stamp}", *span, f"SUMMARY:{ics_escape(summary)}",
                  "STATUS:CONFIRMED" if item["final"] else "STATUS:TENTATIVE"]
        if item["id"] == "workshop":
            place_name = ", ".join(x for x in (ed.get("room"), conf["name"], conf["city"]) if x)
            lines.append(f"LOCATION:{ics_escape(place_name)}")
        lines += [
            f"DESCRIPTION:{ics_escape('Details: ' + link)}",
            f"URL:{link}",
            "TRANSP:OPAQUE" if timed else "TRANSP:TRANSPARENT",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(ics_fold(line) for line in lines) + "\r\n"


def make_portraits(site, editions):
    """Crop each photo in photos/ to a square around the face, into img/people/."""
    if not site["photos"]:
        return []
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise SystemExit("error: photos/ needs Pillow: pip install -r requirements.txt")
    focus = {}
    for ed in editions.values():
        for person in ed["speakers"] + ed["organizers"]:
            focus[person["id"]] = float(person.get("photo_focus", 0.42))
    target = OUT / "img" / "people"
    target.mkdir(parents=True, exist_ok=True)
    notes = []
    for pid, path in site["photos"].items():
        if pid not in focus:
            notes.append(f"photos/{path.name} matches no speaker or organizer id")
            continue
        with Image.open(path) as source:
            im = ImageOps.exif_transpose(source)
            if im.mode in ("P", "LA", "RGBA"):
                im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im.convert("RGBA"))
            im = im.convert("RGB")
        w, h = im.size
        side = min(w, h)
        left = int(min(max(w / 2 - side / 2, 0), w - side))
        top = int(min(max(focus[pid] * h - side / 2, 0), h - side))
        if side < 240:
            notes.append(f"photos/{path.name} is small ({side} pixels); 400 or more looks sharper")
        square = im.crop((left, top, left + side, top + side)).resize((320, 320), Image.LANCZOS)
        square.save(target / f"{pid}.jpg", quality=84, optimize=True, progressive=True)
    return notes


def build(site, editions, pages, resources, reading):
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(ROOT / "static", OUT)
    notes = make_portraits(site, editions)
    env = Environment(
        loader=FileSystemLoader(ROOT / "templates"),
        autoescape=select_autoescape(["html", "xml"]),
        undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    env.filters.update(lowerfirst=lowerfirst, upperfirst=upperfirst, bullet=bullet,
                       plain=make_plain(site["base_url"]), unlink=unlink)
    build_pages(env, site, editions, pages, resources, reading)
    base = site["base_url"]
    missing = {**pages[0], "path": "404.html", "title": "Page not found, VisCo",
               "description": "", "canonical": "", "noindex": True, "jsonld": [],
               "alternates": [], "nav_path": None}
    ctx = page_context(site, editions, missing, pages, resources, reading, site["root_path"])
    (OUT / "404.html").write_text(env.get_template("404.html").render(ctx), encoding="utf-8")
    for year, ed in editions.items():
        ed_ctx = page_context(site, editions, {**pages[0], "edition": year}, pages,
                              resources, reading, "")
        (OUT / str(year) / "call-for-papers.txt").write_text(
            env.get_template(f"{year}/call-for-papers.txt").render(
                {**ed_ctx, "abs": lambda path="": f"{base}/{path}"}), encoding="utf-8")
        (OUT / str(year) / f"visco-{year}-dates.ics").write_text(
            calendar(site, ed), encoding="utf-8", newline="")

    entries = []
    for page in pages:
        if not page["listed"]:
            continue
        sources = ["data", f"templates/{page['template']}", "templates/base.html",
                   "templates/macros.html", "static/css/style.css"]
        changed = git_date(*sources)
        lastmod = f"<lastmod>{changed.isoformat()}</lastmod>" if changed else ""
        entries.append(f"  <url><loc>{escape(base + '/' + page['path'])}</loc>{lastmod}</url>\n")
    (OUT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{''.join(entries)}</urlset>\n", encoding="utf-8")
    (OUT / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\n\nSitemap: {base}/sitemap.xml\n", encoding="utf-8")
    if site.get("indexnow_key"):
        (OUT / f"{site['indexnow_key']}.txt").write_text(site["indexnow_key"], encoding="utf-8")
    return notes


class PageScan(HTMLParser):
    SUBRESOURCES = {"img": ("src", "srcset"), "script": ("src",), "iframe": ("src",),
                    "source": ("src", "srcset"), "video": ("src", "poster"),
                    "audio": ("src",), "embed": ("src",), "object": ("data",),
                    "track": ("src",), "input": ("src",)}
    TEXT_META = ("description", "og:title", "og:description", "og:image:alt")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.texts, self.links, self.subresources, self.jsonld = [], [], [], []
        self.ids, self.meta = set(), {}
        self.h1 = 0
        self.title = ""
        self.canonical = None
        self.lang = None
        self.missing_alt = 0
        self._in_title = False
        self._in_jsonld = False
        self._json = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "html":
            self.lang = a.get("lang")
        elif tag == "h1":
            self.h1 += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            key = a.get("name") or a.get("property")
            if key:
                self.meta[key] = a.get("content") or ""
                if key in self.TEXT_META:
                    self.texts.append(self.meta[key])
        elif tag == "link":
            rel = (a.get("rel") or "").lower().split()
            if "canonical" in rel:
                self.canonical = a.get("href")
            elif "alternate" not in rel:
                self.subresources.append(a.get("href") or "")
        elif tag == "a" and a.get("href") is not None:
            self.links.append(a["href"])
        if tag in self.SUBRESOURCES:
            for attr in self.SUBRESOURCES[tag]:
                if a.get(attr):
                    if attr == "srcset":
                        self.subresources += [p.strip().split(" ")[0] for p in a[attr].split(",")]
                    else:
                        self.subresources.append(a[attr])
        if tag == "img" and "alt" not in a:
            self.missing_alt += 1
        for attr in ("title", "alt", "aria-label"):
            if a.get(attr):
                self.texts.append(a[attr])
        if "url(" in (a.get("style") or ""):
            self.subresources += re.findall(r"url\(['\"]?([^)'\"]+)", a["style"])
        if tag in ("script", "style"):
            self._skip += 1
            if tag == "script" and a.get("type") == "application/ld+json":
                self._in_jsonld = True
                self._json = []

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag in ("script", "style"):
            self._skip -= 1
            if tag == "script" and self._in_jsonld:
                self.jsonld.append("".join(self._json))
                self._in_jsonld = False

    def handle_data(self, data):
        if self._in_jsonld:
            self._json.append(data)
        elif not self._skip:
            if self._in_title:
                self.title += data
            self.texts.append(data)


def url_path_of(file):
    rel = file.relative_to(OUT).as_posix()
    if rel.endswith("index.html"):
        return "/" + rel[: -len("index.html")]
    return "/" + rel


def check(site, pages, external=False):
    errors, warnings = [], []
    base = site["base_url"]
    root_path = site["root_path"]
    scans = {}
    for file in sorted(OUT.rglob("*.html")):
        scan = PageScan()
        scan.feed(file.read_text(encoding="utf-8"))
        scans[file] = scan

    def target_file(path):
        if not path.startswith(root_path):
            return None
        rel = path[len(root_path):]
        candidate = OUT / rel
        if rel == "" or rel.endswith("/"):
            candidate = candidate / "index.html"
        return candidate

    external_links = set()
    for file, scan in scans.items():
        name = file.relative_to(OUT).as_posix()
        is_404 = name == "404.html"
        page_url = "https://site.invalid" + (root_path + url_path_of(file)[1:])
        if not is_404:
            if scan.h1 != 1:
                errors.append(f"{name}: {scan.h1} h1 elements (one expected)")
            if not scan.canonical or not scan.canonical.startswith(base):
                errors.append(f"{name}: canonical link missing or not under {base}")
            title_len = len(scan.title.strip())
            if title_len > 70:
                warnings.append(f"{name}: title has {title_len} characters (search results show about 60)")
            desc = scan.meta.get("description", "")
            if not 50 <= len(desc) <= 170:
                warnings.append(f"{name}: description has {len(desc)} characters (aim for 50 to 160)")
        if not scan.lang:
            errors.append(f"{name}: no lang attribute")
        if scan.missing_alt:
            errors.append(f"{name}: {scan.missing_alt} image(s) without alt text")
        for block in scan.jsonld:
            try:
                json.loads(block)
            except json.JSONDecodeError as exc:
                errors.append(f"{name}: structured data is not valid JSON ({exc})")
        text = " ".join(scan.texts)
        if "TODO" in text:
            (errors if site.get("indexing") else warnings).append(f"{name}: TODO left in the text")
        for src in scan.subresources:
            if re.match(r"(?i)(https?:)?//", src) and not src.startswith(base):
                errors.append(f"{name}: loads {src} from another host (blocked or slow in some countries)")
        for href in scan.links:
            if href.startswith(("mailto:", "tel:")):
                continue
            absolute = urllib.parse.urljoin(page_url, href)
            parts = urllib.parse.urlsplit(absolute)
            if href.startswith(base):
                parts = urllib.parse.urlsplit(href.replace(base, "https://site.invalid" + root_path.rstrip("/"), 1))
            elif parts.netloc != "site.invalid":
                external_links.add(href.split("#")[0])
                continue
            target = target_file(parts.path)
            if target is None or not target.exists():
                if target is not None and target.with_suffix("").is_dir():
                    errors.append(f"{name}: link {href} needs a trailing slash")
                else:
                    errors.append(f"{name}: broken link {href}")
                continue
            if parts.fragment and target.suffix == ".html":
                if parts.fragment not in scans[target].ids:
                    errors.append(f"{name}: link {href} points to a missing anchor")
    for css in OUT.rglob("*.css"):
        content = css.read_text(encoding="utf-8")
        for src in re.findall(r"url\(['\"]?([^)'\"]+)", content) + re.findall(r"@import\s+['\"]([^'\"]+)", content):
            if re.match(r"(?i)(https?:)?//", src):
                errors.append(f"{css.relative_to(OUT)}: loads {src} from another host")
    if external:
        failures = check_external(sorted(external_links))
        print(f"External links: {len(external_links)} checked, {len(failures)} failed")
        errors += failures
    return errors, warnings


def fetch_status(url):
    headers = {"User-Agent": "Mozilla/5.0 (link check for the VisCo website)"}
    for method in ("HEAD", "GET"):
        try:
            req = urllib.request.Request(url, method=method, headers=headers)
            with urllib.request.urlopen(req, timeout=25) as resp:
                return resp.status
        except urllib.error.HTTPError as exc:
            if method == "GET" or exc.code not in (403, 405, 501):
                return exc.code
        except Exception as exc:  # network errors, timeouts
            if method == "GET":
                return str(exc)
    return None


def check_external(urls):
    def ok(status):
        return isinstance(status, int) and status < 400

    def status_of(url):
        # Slow university servers time out or answer 502 now and then: ask twice.
        status = fetch_status(url)
        if not ok(status) and not (isinstance(status, int) and status < 500):
            time.sleep(5)
            status = fetch_status(url)
        return status

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(status_of, urls))
    return [f"external link {url} answered {status}" for url, status in zip(urls, results) if not ok(status)]


def indexnow(site, pages):
    key = site.get("indexnow_key")
    if not site.get("indexing") or not key:
        print("IndexNow: skipped (indexing is off, or no key in site.yml)")
        return 0
    base = site["base_url"]
    payload = {
        "host": urllib.parse.urlsplit(base).netloc,
        "key": key,
        "keyLocation": f"{base}/{key}.txt",
        "urlList": [f"{base}/{p['path']}" for p in pages if p["listed"]],
    }
    req = urllib.request.Request(
        "https://api.indexnow.org/indexnow", data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            print(f"IndexNow: {len(payload['urlList'])} pages sent, answer {resp.status}")
            return 0
    except urllib.error.HTTPError as exc:
        print(f"IndexNow: answer {exc.code} {exc.reason}")
        return 1


def serve(port):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(OUT))
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as httpd:
        print(f"Serving _site on http://localhost:{port}/ (Ctrl+C to stop)")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


def main():
    parser = argparse.ArgumentParser(description="Build and check the VisCo website.")
    parser.add_argument("--serve", action="store_true", help="serve _site after building")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--external", action="store_true", help="check external links too")
    parser.add_argument("--indexnow", action="store_true", help="send the pages to IndexNow")
    args = parser.parse_args()

    site, editions, resources, reading = load_content()
    site["updated"] = git_date("data", "templates", "static", "photos") or dt.date.today()
    pages = collect_pages(site, editions)
    if args.indexnow:
        return indexnow(site, pages)

    notes = build(site, editions, pages, resources, reading)
    errors, warnings = check(site, pages, external=args.external)
    warnings += notes
    errors += reviewing_problems(editions)
    items = open_items(site, editions)

    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    print(f"Built {len(pages)} pages into {OUT.name}/ ({size / 1024:.0f} kB in all)")
    hidden = [p["path"] for p in pages if p["noindex"]]
    if not site.get("indexing"):
        print("Indexing is off: every page carries noindex (indexing: false in site.yml)")
    elif hidden:
        print(f"Indexing is on, except for: {', '.join(hidden)}")
    for text in warnings:
        print(f"warning: {text}")
    if items:
        print("Open items:")
        for text in items:
            print(f"  {text}")
    for text in errors:
        print(f"error: {text}")
    if errors:
        print(f"{len(errors)} error(s)")
        return 1
    if args.serve:
        serve(args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
