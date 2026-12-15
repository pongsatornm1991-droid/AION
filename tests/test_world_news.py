import tempfile
import unittest
from datetime import datetime, timezone

from brain.memory import MemoryEngine
from brain.world_news import FEEDS, WorldNews, parse_feed

NOW = datetime(2026, 12, 16, 3, 0, tzinfo=timezone.utc)


def rss(*items):
    body = "".join(
        f"<item><title>{t}</title><link>{l}</link><description>&lt;p&gt;{d}&lt;/p&gt;</description>"
        f"<pubDate>Tue, 15 Dec 2026 20:00:00 GMT</pubDate></item>" for t, l, d in items)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>{body}</channel></rss>'.encode()


class ParseTests(unittest.TestCase):
    def test_parses_rss_strips_markup_and_reads_the_date(self):
        items = parse_feed(rss(("Euro banknotes redesigned", "https://a.test/1", "New <b>designs</b> shown")))
        self.assertEqual("Euro banknotes redesigned", items[0]["title"])
        self.assertEqual("New designs shown", items[0]["summary"])
        self.assertTrue(items[0]["published"].startswith("2026-12-15T20:00"))

    def test_parses_atom_and_rdf(self):
        atom = (b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Atom story</title>'
                b'<link href="https://a.test/atom"/><summary>s</summary><updated>2026-12-15T10:00:00Z</updated></entry></feed>')
        self.assertEqual("https://a.test/atom", parse_feed(atom)[0]["link"])
        rdf = (b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/">'
               b'<item><title>Rdf story</title><link>https://a.test/rdf</link></item></rdf:RDF>')
        self.assertEqual("Rdf story", parse_feed(rdf)[0]["title"])

    def test_a_doctype_or_entities_are_refused(self):
        bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><rss><channel><item><title>&a;</title></item></channel></rss>'
        with self.assertRaises(ValueError):
            parse_feed(bomb)

    def test_items_without_a_title_or_an_http_link_are_dropped(self):
        self.assertEqual([], parse_feed(rss(("", "https://a.test/1", ""), ("Title", "javascript:alert(1)", ""))))


class WorldNewsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.memory = MemoryEngine(root=self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _news(self, by_feed, feeds=None):
        feeds = feeds or [dict(f) for f in FEEDS[:len(by_feed)]]
        urls = {feed["url"]: body for feed, body in zip(feeds, by_feed)}

        def fetch(url):
            body = urls[url]
            if isinstance(body, Exception):
                raise body
            return body
        return WorldNews(self.memory, fetcher=fetch, feeds=feeds, now=NOW)

    def test_ingest_remembers_each_item_once_and_survives_a_dead_feed(self):
        news = self._news([rss(("Story one here", "https://a.test/1", "d")), OSError("down"),
                           rss(("Story two here", "https://b.test/2", "d"))])
        first = news.ingest()
        self.assertEqual(2, first["added"])
        self.assertEqual(["bbc-asia"], [f["feed"] for f in first["failed"]])
        self.assertEqual(0, news.ingest()["added"])
        self.assertEqual(2, len(self.memory.all("world_news")))

    def test_every_feed_failing_is_reported(self):
        news = self._news([OSError("a"), OSError("b")])
        self.assertEqual("all-failed", news.ingest()["stage"])

    def test_an_event_reported_by_several_outlets_becomes_one_cluster(self):
        news = self._news([
            rss(("First major redesign of Euro banknotes revealed", "https://bbc.test/1", "")),
            rss(("Birds, rivers to feature on new euro banknotes after makeover", "https://st.test/1", "")),
            rss(("ECB presents new euro banknotes", "https://dw.test/1", "")),
            rss(("Mizuho CEO targets 16% ROE to join ranks of top global banks", "https://jt.test/1", "")),
            rss(("EU sanctions top Rwandan mining CEO over mineral traffic", "https://f24.test/1", "")),
        ])
        news.ingest()
        clusters = news.clusters()
        self.assertEqual(1, len(clusters))
        self.assertEqual(3, clusters[0]["outlets"])
        # "top" and "CEO" alone must not merge two unrelated stories
        self.assertNotIn("Mizuho", " ".join(h[2] for h in clusters[0]["headlines"]))

    def test_violence_and_live_politics_are_remembered_but_never_offered(self):
        news = self._news([
            rss(("Gunman shoots five in market attack", "https://a.test/1", ""),
                ("Election campaign heats up as vote nears", "https://a.test/2", ""),
                ("Scientists map the deepest ocean trench", "https://a.test/3", "")),
        ])
        news.ingest()
        self.assertEqual(3, len(self.memory.all("world_news")))
        self.assertEqual(["Scientists map the deepest ocean trench"], [i["title"] for i in news.standalone()])


if __name__ == "__main__":
    unittest.main()
