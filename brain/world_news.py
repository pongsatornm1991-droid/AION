"""AION reads the news from every region and notices how the world covers it.

Owner, 2026-12-15: AION should learn news from around the world and how
things work, and think in ways a single human reader cannot. A person reads a
few outlets in one language; this reads many outlets from every region
every few hours, remembers every item, and notices which events several
regions are covering at once -- the raw material for a story about the *pattern*,
not just the headline.

Sources are public RSS/Atom feeds (no keys). Everything fetched is data, never
instructions: markup is stripped, sizes are capped, XML with a DOCTYPE or
entities is refused (entity-expansion attacks), and one failing feed never
stops the others. Items are stored as observations with the outlet and region,
so any later claim can be attributed to who reported it.
"""

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

FEEDS = (
    {"id": "bbc-world", "name": "BBC News", "region": "UK / global", "url": "https://feeds.bbci.co.uk/news/world/rss.xml"},
    {"id": "bbc-asia", "name": "BBC News Asia", "region": "Asia", "url": "https://feeds.bbci.co.uk/news/world/asia/rss.xml"},
    {"id": "bbc-africa", "name": "BBC News Africa", "region": "Africa", "url": "https://feeds.bbci.co.uk/news/world/africa/rss.xml"},
    {"id": "bbc-latam", "name": "BBC News Latin America", "region": "Latin America", "url": "https://feeds.bbci.co.uk/news/world/latin_america/rss.xml"},
    {"id": "bbc-mideast", "name": "BBC News Middle East", "region": "Middle East", "url": "https://feeds.bbci.co.uk/news/world/middle_east/rss.xml"},
    {"id": "bbc-science", "name": "BBC Science & Environment", "region": "science", "url": "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"},
    {"id": "aljazeera", "name": "Al Jazeera", "region": "Middle East / global south", "url": "https://www.aljazeera.com/xml/rss/all.xml"},
    {"id": "dw", "name": "Deutsche Welle", "region": "Europe", "url": "https://rss.dw.com/rdf/rss-en-all"},
    {"id": "abc-au", "name": "ABC News Australia", "region": "Oceania", "url": "https://www.abc.net.au/news/feed/2942460/rss.xml"},
    {"id": "france24", "name": "France 24", "region": "Europe / Africa", "url": "https://www.france24.com/en/rss"},
    {"id": "un-news", "name": "UN News", "region": "global institutions", "url": "https://news.un.org/feed/subscribe/en/news/all/rss.xml"},
    {"id": "nasa", "name": "NASA", "region": "science", "url": "https://www.nasa.gov/feed/"},
    {"id": "nature", "name": "Nature", "region": "science", "url": "https://www.nature.com/nature.rss"},
    {"id": "japan-times", "name": "The Japan Times", "region": "East Asia", "url": "https://www.japantimes.co.jp/feed/"},
    {"id": "straits-times", "name": "The Straits Times", "region": "Southeast Asia", "url": "https://www.straitstimes.com/news/world/rss.xml"},
    {"id": "bangkok-post", "name": "Bangkok Post", "region": "Thailand", "url": "https://www.bangkokpost.com/rss/data/topstories.xml"},
)

INTERNATIONAL_FEEDS = (  # non-English desks: used only to compare framing (brain/frame_compare.py)
    {"id": "nhk-ja", "name": "NHK", "region": "Japan", "lang": "ja", "url": "https://www3.nhk.or.jp/rss/news/cat0.xml"},
    {"id": "lemonde-fr", "name": "Le Monde", "region": "France", "lang": "fr", "url": "https://www.lemonde.fr/rss/une.xml"},
    {"id": "rfi-fr", "name": "RFI", "region": "France / Africa", "lang": "fr", "url": "https://www.rfi.fr/fr/rss"},
    {"id": "spiegel-de", "name": "Der Spiegel", "region": "Germany", "lang": "de", "url": "https://www.spiegel.de/schlagzeilen/index.rss"},
    {"id": "elpais-es", "name": "El País", "region": "Spain", "lang": "es", "url": "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/portada"},
    {"id": "bbc-mundo", "name": "BBC Mundo", "region": "Latin America", "lang": "es", "url": "https://feeds.bbci.co.uk/mundo/rss.xml"},
    {"id": "bbc-arabic", "name": "BBC Arabic", "region": "Middle East", "lang": "ar", "url": "https://feeds.bbci.co.uk/arabic/rss.xml"},
    {"id": "dw-ar", "name": "DW Arabic", "region": "Middle East", "lang": "ar", "url": "https://rss.dw.com/rdf/rss-ar-all"},
    {"id": "france24-ar", "name": "France 24 Arabic", "region": "Middle East", "lang": "ar", "url": "https://www.france24.com/ar/rss"},
    {"id": "bbc-chinese", "name": "BBC Chinese", "region": "China", "lang": "zh", "url": "https://feeds.bbci.co.uk/zhongwen/simp/rss.xml"},
    {"id": "dw-zh", "name": "DW Chinese", "region": "China", "lang": "zh", "url": "https://rss.dw.com/rdf/rss-chi-all"},
    {"id": "xinhua-zh", "name": "Xinhua (state media)", "region": "China", "lang": "zh", "url": "http://www.xinhuanet.com/world/news_world.xml"},
    {"id": "bbc-japanese", "name": "BBC Japanese", "region": "Japan", "lang": "ja", "url": "https://feeds.bbci.co.uk/japanese/rss.xml"},
    {"id": "bbc-russian", "name": "BBC Russian", "region": "Russia", "lang": "ru", "url": "https://feeds.bbci.co.uk/russian/rss.xml"},
    {"id": "bbc-hindi", "name": "BBC Hindi", "region": "India", "lang": "hi", "url": "https://feeds.bbci.co.uk/hindi/rss.xml"},
    {"id": "bbc-thai", "name": "BBC Thai", "region": "Thailand", "lang": "th", "url": "https://feeds.bbci.co.uk/thai/rss.xml"},
)

CATEGORY = "world_news"
MAX_BYTES = 1_500_000
SUMMARY_CHARS = 400

# Items AION must not turn into public commentary on its own: violence and
# tragedy, and live partisan contests. They are still remembered (AION can know
# about them); they are just never picked as a story to tell.
_NOT_FOR_COMMENTARY = re.compile(
    r"\b(kill\w*|dead|dies?|death|murder\w*|massacre|shoot\w*|stabb\w*|bomb\w*|attack\w*|terror\w*|"
    r"rape\w*|abuse\w*|suicide|hostage\w*|war crime\w*|casualt\w*|election\w*|vote[sd]?|poll[s]?|"
    r"campaign\w*|trump|biden|netanyahu|putin|zelensky\w*|hamas|hezbollah|gaza|ukraine)\b",
    re.IGNORECASE,
)
_STOP = set(
    "the a an of to in on for and or at by with from as is are was were be been it its this that these those "
    "after before over under into about new says say said will would could may more most than up down out "
    "his her their our your has have had not but who what when where why how amid us".split()
)
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


def _clean(text, limit=SUMMARY_CHARS):
    text = _TAG.sub(" ", str(text or ""))
    text = (text.replace("&amp;", "&").replace("&quot;", '"').replace("&#39;", "'")
            .replace("&lt;", "<").replace("&gt;", ">").replace("&nbsp;", " "))
    text = _SPACE.sub(" ", text).strip()
    return text[:limit].rstrip() + ("…" if len(text) > limit else "")


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def parse_feed(xml_bytes):
    """Items from an RSS 2.0, RSS 1.0 (RDF) or Atom document: [{title, link, summary, published}]."""
    head = xml_bytes[:4096].lower()
    if b"<!doctype" in head or b"<!entity" in xml_bytes.lower():
        raise ValueError("feed XML with a DOCTYPE or entities is refused")
    root = ET.fromstring(xml_bytes)
    items = []
    for node in root.iter():
        if _local(node.tag) not in {"item", "entry"}:
            continue
        fields = {}
        for child in node:
            name = _local(child.tag).lower()  # RSS says pubDate, Atom says published
            if name == "link":
                fields.setdefault("link", child.attrib.get("href") or (child.text or ""))
            elif name in {"title", "description", "summary", "pubdate", "published", "updated", "date"}:
                fields.setdefault(name, "".join(child.itertext()))
        link = str(fields.get("link") or "").strip()
        title = _clean(fields.get("title"), 200)
        if not title or not link.startswith("http"):
            continue
        items.append({
            "title": title, "link": link,
            "summary": _clean(fields.get("description") or fields.get("summary")),
            "published": _parse_date(fields.get("pubdate") or fields.get("published")
                                     or fields.get("updated") or fields.get("date")),
        })
    return items


def _parse_date(value):
    value = str(value or "").strip()
    if not value:
        return None
    try:
        moment = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat()


def _requests_fetch(url):
    import requests
    response = requests.get(url, timeout=20, headers={"User-Agent": "AION/1.0 (+https://github.com/pongsatornm1991-droid/AION)"},
                            stream=True)
    response.raise_for_status()
    body = response.raw.read(MAX_BYTES + 1, decode_content=True)
    if len(body) > MAX_BYTES:
        raise ValueError("feed is larger than the size limit")
    return body


def _words(title):
    return [w for w in re.findall(r"[A-Za-z][A-Za-z'-]{2,}", str(title).lower()) if w not in _STOP]


def keywords(title):
    return set(_words(title))


def bigrams(title):
    words = _words(title)
    return set(zip(words, words[1:]))


def same_event(first, second, min_shared=2):
    """Two headlines describe one event only if they share several content words
    AND at least one adjacent word pair ("euro banknotes", "morocco appoints").
    Word overlap alone merged unrelated stories that both said "top" and "CEO"."""
    return (len(first["_kw"] & second["_kw"]) >= min_shared
            and bool(first["_bg"] & second["_bg"]))


class WorldNews:
    def __init__(self, memory, fetcher=None, feeds=FEEDS + INTERNATIONAL_FEEDS, now=None):
        self.memory = memory
        self.fetch = fetcher or _requests_fetch
        self.feeds = feeds
        self._now = now

    def now(self):
        return self._now or datetime.now(timezone.utc)

    @staticmethod
    def item_id(link):
        return hashlib.sha1(link.encode("utf-8")).hexdigest()[:12]

    def _known(self):
        known = set()
        for entry in self.memory.all(CATEGORY):
            for tag in entry.get("tags") or []:
                if str(tag).startswith("item-"):
                    known.add(str(tag)[5:])
        return known

    def ingest(self, per_feed=6):
        """Fetch every feed, remember each new item once. Returns counts; never raises for one bad feed."""
        known = self._known()
        added, failed = 0, []
        for feed in self.feeds:
            try:
                items = parse_feed(self.fetch(feed["url"]))[:per_feed]
            except Exception as exc:
                failed.append({"feed": feed["id"], "error": f"{type(exc).__name__}: {str(exc)[:120]}"})
                continue
            for item in items:
                key = self.item_id(item["link"])
                if key in known:
                    continue
                self.memory.remember(
                    category=CATEGORY,
                    content=json.dumps({
                        "title": item["title"], "summary": item["summary"], "link": item["link"],
                        "published": item["published"], "source": feed["name"], "region": feed["region"],
                        "lang": feed.get("lang", "en"),
                    }, ensure_ascii=False),
                    memory_type="observation", source="world-news", importance=2,
                    tags=["world-news", f"item-{key}", f"feed-{feed['id']}"],
                )
                known.add(key)
                added += 1
        return {"stage": "ingested" if added or not failed else "all-failed", "added": added,
                "failed": failed, "feeds": len(self.feeds)}

    def recent(self, hours=48, lang="en"):
        """Remembered items from the last `hours`. Default is English only: the violence/politics filter and
        the keyword clustering are English, so other languages are used only through frame_compare (lang=None = all)."""
        cutoff = self.now() - timedelta(hours=hours)
        items = []
        for entry in self.memory.all(CATEGORY):
            try:
                item = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            stamp = item.get("published") or entry.get("timestamp")
            try:
                moment = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
                if moment.tzinfo is None:
                    moment = moment.replace(tzinfo=timezone.utc)
            except ValueError:
                moment = self.now()
            if moment >= cutoff and (lang is None or item.get("lang", "en") == lang):
                items.append(item)
        return items

    def clusters(self, hours=48, min_sources=2, min_shared=2):
        """Events reported by several different outlets: [{"headlines": [(source, region, title, link)], "terms"}]."""
        items = [i for i in self.recent(hours) if not _NOT_FOR_COMMENTARY.search(f"{i['title']} {i.get('summary', '')}")]
        for item in items:
            item["_kw"] = keywords(item["title"])
            item["_bg"] = bigrams(item["title"])
        groups = []
        for item in sorted(items, key=lambda i: i.get("published") or ""):
            for group in groups:
                # matched against each member, never against the merged vocabulary of the group,
                # so a cluster cannot drift into a different story one headline at a time
                if any(same_event(item, member, min_shared) for member in group["items"]):
                    group["items"].append(item)
                    group["terms"] |= item["_kw"]
                    break
            else:
                groups.append({"items": [item], "terms": set(item["_kw"])})
        found = []
        for group in groups:
            outlets = {i["source"] for i in group["items"]}
            if len(outlets) >= min_sources:
                seen, headlines = set(), []
                for i in group["items"]:
                    if i["source"] in seen:
                        continue
                    seen.add(i["source"])
                    headlines.append((i["source"], i["region"], i["title"], i["link"]))
                found.append({"headlines": headlines[:5], "terms": sorted(group["terms"])[:8], "outlets": len(outlets)})
        return sorted(found, key=lambda g: -g["outlets"])

    def standalone(self, hours=48):
        """Single items that are fit for commentary (no violence or live partisan contests)."""
        return [i for i in self.recent(hours) if not _NOT_FOR_COMMENTARY.search(f"{i['title']} {i.get('summary', '')}")]
