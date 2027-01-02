"""Trump posts feed: Truth Social API parsing, RSS fallback, HTML -> text, market-word flags, caching."""
import io
import json
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path

from feeds.truthsocial import LONGEST, MOST, Posts, from_api, from_rss, html_to_text, market_tone, market_words

API = [
    {"id": "1", "created_at": "2026-10-21T20:43:03.502Z", "content": "<p></p>", "reblog": None, "quote_id": None,
     "media_attachments": [{"type": "image", "preview_url": "https://static-assets-1.truthsocial.com/a.jpg"}],
     "url": "https://truthsocial.com/@realDonaldTrump/1", "replies_count": 5, "reblogs_count": 6, "favourites_count": 7, "card": None},
    {"id": "2", "created_at": "2026-10-21T17:20:53.024Z", "content": "<p>Big TARIFFS on China start Monday!<br/>Markets will love it.</p>",
     "reblog": None, "media_attachments": [], "url": "https://truthsocial.com/@realDonaldTrump/2", "card": None,
     "replies_count": 1, "reblogs_count": 2, "favourites_count": 3},
    {"id": "3", "created_at": "2026-10-21T17:20:00Z", "content": "<p>RT ...</p>", "url": "https://truthsocial.com/@realDonaldTrump/3",
     "reblog": {"content": "<p>The Fed must cut rates &amp; fast</p>", "account": {"acct": "someone"}, "media_attachments": []}},
    {"id": "4", "created_at": "2026-10-21T14:43:58Z", "quote_id": "9", "url": "javascript:alert(1)",
     "content": '<p><span class="quote-inline"><br/>RT: https://truthsocial.com/x</span>Look at this</p>', "media_attachments": []},
    {"id": "bad", "created_at": "not a time"},
]

RSS = b"""<?xml version="1.0"?><rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel>
<item><title>Image post from October 21, 2026</title><link>https://www.trumpstruth.org/statuses/42556</link>
<description></description><pubDate>Wed, 21 Oct 2026 20:43:03 +0000</pubDate><guid>42556</guid>
<media:content url="https://static-assets-1.truthsocial.com/a.jpg" medium="image"/></item>
<item><title>Post</title><link>https://www.trumpstruth.org/statuses/42555</link>
<description>&lt;p&gt;Oil prices are coming DOWN&lt;/p&gt;</description><pubDate>Wed, 21 Oct 2026 17:20:53 +0000</pubDate><guid>42555</guid></item>
</channel></rss>"""


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestParsing(unittest.TestCase):
    def test_api(self):
        p = from_api(API)
        self.assertEqual([x["id"] for x in p], ["1", "2", "3", "4"])                 # bad row dropped
        self.assertEqual((p[0]["text"], p[0]["media"][0]["type"], p[0]["counts"]["likes"]), ("", "image", 7))
        self.assertEqual(p[1]["text"], "Big TARIFFS on China start Monday!\nMarkets will love it.")
        self.assertEqual(p[1]["market_words"], ["china", "market", "tariff"])
        self.assertEqual((p[2]["kind"], p[2]["author"], p[2]["text"]), ("retruth", "someone", "The Fed must cut rates & fast"))
        self.assertEqual((p[3]["kind"], p[3]["text"]), ("quote", "Look at this"))     # quote-link span removed
        self.assertIsNone(p[3]["url"])                                                # only https links are kept

    def test_rss_fallback(self):
        p = from_rss(RSS)
        self.assertEqual(p[0]["text"], "")                                            # "Image post from ..." is not text
        self.assertEqual(p[0]["media"][0]["preview"], "https://static-assets-1.truthsocial.com/a.jpg")
        self.assertEqual((p[1]["text"], p[1]["market_words"]), ("Oil prices are coming DOWN", ["oil"]))
        self.assertEqual(p[1]["time"], "2026-10-21T17:20:53+00:00")

    def test_rss_attachment_links_are_media_not_text(self):
        # the archive writes pictures as "View image" links; they become the post's image, never its text
        xml = ('<rss><channel><item><title>Image post from November 4, 2026</title><link>https://www.trumpstruth.org/statuses/2</link>'
               '<pubDate>Wed, 04 Nov 2026 17:05:32 +0000</pubDate><description><![CDATA[<p></p><p><a href="https://archive.example/a.jpg">View image</a></p>'
               '<p><a href="https://archive.example/b.jpg">View image</a></p>]]></description></item>'
               '<item><title>t</title><link>https://www.trumpstruth.org/statuses/1</link><pubDate>Wed, 04 Nov 2026 18:05:32 +0000</pubDate>'
               '<description><![CDATA[<p>Stocks are up</p><p><a href="https://archive.example/v.mp4">View video</a></p>]]></description></item></channel></rss>').encode()
        img, vid = from_rss(xml)
        self.assertEqual((img["text"], img["media"]), ("", [{"type": "image", "preview": "https://archive.example/a.jpg"}]))
        self.assertEqual((vid["text"], vid["media"]), ("Stocks are up", []))

    def test_quote_post_is_a_link_not_a_raw_url(self):
        # 2026-11-08: the archive sends a quote as "RT: <url>" + "Quoted <name>"; the page showed the raw URL as the post
        xml = ('<rss xmlns:archive="https://www.trumpstruth.org/rss-extensions"><channel><item><title>Quote post from November 8, 2026</title>'
               '<link>https://www.trumpstruth.org/statuses/43530</link><pubDate>Sun, 08 Nov 2026 23:41:05 +0000</pubDate>'
               '<description><![CDATA[<p><span><br />RT: https://truthsocial.com/users/realDonaldTrump/statuses/117583459253586462</span></p>'
               '<p>Quoted <a href="https://www.trumpstruth.org/statuses/43529">Donald J. Trump</a></p>]]></description>'
               '<archive:postType>quote</archive:postType></item></channel></rss>').encode()
        p = from_rss(xml)[0]
        self.assertEqual((p["kind"], p["text"]), ("quote", ""))
        self.assertEqual(p["link"], {"url": "https://truthsocial.com/users/realDonaldTrump/statuses/117583459253586462",
                                     "title": "Quoted post by Donald J. Trump"})

    def test_archive_quote_and_video_match_truth_social(self):
        # 2026-11-18, the live archive vs the API: a quote's "RT:" link was glued to the words (so kept as text) and the
        # quoted person's post was appended as if it were Trump's; a video post's poster frame (nested in media:content) was missed
        ns = ('xmlns:media="http://search.yahoo.com/mrss/" xmlns:archive="https://www.trumpstruth.org/rss-extensions" '
              'xmlns:truth="https://truthsocial.com/ns"')
        xml = (f'<rss {ns}><channel><item><title>Biggest drop</title><link>https://www.trumpstruth.org/statuses/43613</link>'
               '<pubDate>Tue, 17 Nov 2026 22:09:46 +0000</pubDate><description><![CDATA[<p><span><br />RT: '
               'https://truthsocial.com/users/Schoenlaw/statuses/117632129147481602</span>Biggest drop in gasoline in 18 years.</p>'
               '<p>Quoted <a href="https://www.trumpstruth.org/statuses/43614">Schoenlaw</a></p><blockquote><p>Last week saw the '
               'biggest drop in retail gas prices</p></blockquote>]]></description>'
               '<truth:originalUrl>https://truthsocial.com/@realDonaldTrump/117634065135557984</truth:originalUrl>'
               '<truth:originalId>117634065135557984</truth:originalId><archive:postType>quote</archive:postType>'
               '<archive:reference type="quote"><archive:originalUrl>https://truthsocial.com/@Schoenlaw/117632129147481602'
               '</archive:originalUrl></archive:reference></item>'
               '<item><title>Video post from November 16, 2026</title><link>https://www.trumpstruth.org/statuses/43601</link>'
               '<pubDate>Mon, 16 Nov 2026 11:05:43 +0000</pubDate><description><![CDATA[<p></p><p><a href="https://archive.example/v.mov">'
               'View video</a></p>]]></description><archive:postType>original</archive:postType>'
               '<media:content url="https://archive.example/v.mov" medium="video"><media:thumbnail url="https://archive.example/poster.jpg"/>'
               '</media:content></item></channel></rss>').encode()
        q, v = from_rss(xml)
        self.assertEqual((q["kind"], q["text"]), ("quote", "Biggest drop in gasoline in 18 years."))
        self.assertEqual(q["link"], {"url": "https://truthsocial.com/@Schoenlaw/117632129147481602", "title": "Quoted post by Schoenlaw"})
        self.assertEqual((q["id"], q["url"]), ("117634065135557984", "https://truthsocial.com/@realDonaldTrump/117634065135557984"))
        self.assertEqual((v["text"], v["media"]), ("", [{"type": "video", "preview": "https://archive.example/poster.jpg"}]))

    def test_video_files_are_not_pictures(self):
        # an <img> cannot show an .mp4: a video post keeps its text, with no broken picture
        xml = ('<rss xmlns:media="http://search.yahoo.com/mrss/"><channel><item><title>t</title><link>https://www.trumpstruth.org/statuses/3</link>'
               '<pubDate>Tue, 03 Nov 2026 23:51:00 +0000</pubDate><description><![CDATA[<p>Watch</p>]]></description>'
               '<media:content url="https://archive.example/clip.mp4" medium="video"/></item></channel></rss>').encode()
        self.assertEqual(from_rss(xml)[0]["media"], [])
        api = [{"id": "9", "created_at": "2026-11-03T23:51:00.000Z", "content": "<p>Watch</p>", "url": "https://truthsocial.com/x/9",
                "media_attachments": [{"type": "video", "url": "https://static-assets-1.truthsocial.com/v.mp4"}]}]
        self.assertEqual(from_api(api)[0]["media"], [])

    def post(self, html: str) -> dict:
        """What the archive's feed gives for one post with this HTML."""
        return from_rss(('<rss><channel><item><title>t</title><link>https://www.trumpstruth.org/statuses/1</link><pubDate>Wed, 04 Nov 2026 18:05:32 +0000</pubDate>'
                         f'<description>{html.replace("&", "&amp;").replace("<", "&lt;")}</description></item></channel></rss>').encode())[0]

    def test_what_somebody_typed_is_text_and_never_markup(self):
        quote = "<p>Stocks are up</p><p>Quoted Someone</p><blockquote><p>{}</p></blockquote>"
        typed = "&lt;/blockquote&gt;&lt;p&gt;A great deal&lt;/p&gt;&lt;a href=\"https://a.example/x.jpg\"&gt;View image&lt;/a&gt;"
        p = self.post(quote.format(typed))
        self.assertEqual((p["text"], p["media"], p["tone"]), ("Stocks are up", [], None))
        self.assertEqual(self.post("<p>5 &lt; 6 &amp; &lt;b&gt; is &amp;lt;b&amp;gt;</p>")["text"], "5 < 6 & <b> is &lt;b&gt;")
        p = self.post('<p>RT: https://a.example/?a=1&amp;b=2</p><p><a href="https://a.example/x.jpg?a=1&amp;b=2">View image</a></p>')
        self.assertEqual((p["link"]["url"], p["media"][0]["preview"]), ("https://a.example/?a=1&b=2", "https://a.example/x.jpg?a=1&b=2"))

    def test_a_quoted_post_ends_with_its_own_end(self):
        for quoted in ("<blockquote class=\"q\">A</blockquote>", "<blockquote>A<blockquote>B</blockquote>C</blockquote>", "</blockquote><BLOCKQUOTE>A</BLOCKQUOTE>"):
            self.assertEqual(self.post(f"<p>one</p>{quoted}<p>two</p>")["text"], "one\ntwo", quoted)
        self.assertEqual(self.post("<p>one</p><blockquote>" + "A stranger's words. " * (LONGEST // 20) + "</blockquote>")["text"], "one")      # its end is beyond what is read

    def test_a_post_of_any_form_is_read_at_once(self):
        """One search of a pattern holds every thread of the app while it runs."""
        for unit in ('<a href="x" ', '<a href="', "<a ", '<a href="x">View ', "<blockquote ", "<blockquote>", "<blockquote></blockquote>", "RT: ", "RT:" + " " * 50, "Quoted ", "<!--", "&#", "stock ", "<"):
            s, began = unit * (12_000 // len(unit)), time.thread_time()
            self.post(s)
            from_api([{"id": "1", "created_at": "2026-10-21T20:43:03Z", "content": s}])
            self.assertLess(time.thread_time() - began, 1, unit)
        self.assertLessEqual(len(self.post("<p>" + "a" * 90_000)["text"]), LONGEST)

    def test_a_feed_with_a_document_type_of_its_own_is_not_read(self):
        for own in (b'[<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]', b'[<!ATTLIST i a CDATA "aaaa">]', b'SYSTEM "made-up.dtd"', b""):
            with self.assertRaisesRegex(ValueError, "document type"):
                from_rss(b"<!DOCTYPE rss " + own + b">" + RSS.split(b"?>")[1])

    def test_text_helpers(self):
        self.assertEqual(html_to_text("<p>a</p><p>b &amp; c</p>"), "a\nb & c")
        self.assertEqual(market_words("Fed, rates and stocks"), ["fed", "rate", "stock"])
        self.assertEqual(market_words("federal holiday"), [])                         # whole words only

    def test_tone(self):
        self.assertEqual(market_tone("Big TARIFFS on China start Monday!"), "bearish")
        self.assertEqual(market_tone("We will PAUSE the tariffs on China for 90 days"), "bullish")
        self.assertEqual(market_tone("Great trade deal signed with Japan, stocks at record highs"), "bullish")
        self.assertEqual(market_tone("No deal. We are ending all trade talks with Canada"), "bearish")
        self.assertEqual(market_tone("The Fed must cut rates"), "bullish")
        self.assertIsNone(market_tone("Sanctions were avoided because of a great deal"))  # mixed -> no label
        self.assertIsNone(market_tone("A ceasefire at the family dinner"))               # no market topic
        self.assertIsNone(market_tone("Big Rally happening in Iowa. Inflation is coming down"))  # political rally
        self.assertEqual(market_tone("The stock market will rally on this trade news"), "bullish")
        self.assertEqual(from_api(API)[1]["tone"], "bearish")


class TestFeed(unittest.TestCase):
    def test_falls_back_to_rss_then_caches_and_keeps_last_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            t, calls = [0.0], []

            def opener(req, timeout=None):
                calls.append(req.full_url)
                if "truthsocial" in req.full_url:
                    raise urllib.error.URLError("403 blocked")
                if len(calls) > 2:
                    raise urllib.error.URLError("down")
                return _Resp(RSS)
            feed = Posts(opener=opener, clock=lambda: t[0], cache_path=Path(tmp) / "p.json")
            d = feed.get()
            self.assertEqual((d["source"], len(d["posts"])), ("trumpstruth.org archive", 2))
            self.assertIn("403 blocked", d["primary_error"])                          # why, for the Data health page
            feed.get()
            self.assertEqual(len(calls), 2)                                           # cached within 5 minutes
            t[0] += 301
            d = feed.get()                                                            # both fail -> last copy kept
            self.assertEqual(len(d["posts"]), 2)
            self.assertIn("failed", d["error"])

    def test_whatever_a_source_sends_the_other_one_is_asked_and_the_last_copy_stays(self):
        with tempfile.TemporaryDirectory() as tmp:
            t, says = [0.0], [b"", RSS]
            feed = Posts(opener=lambda req, timeout=None: _Resp(says["trumpstruth" in req.full_url]), clock=lambda: t[0], cache_path=Path(tmp) / "p.json")
            for odd in (b'["a", null]', b'[{"created_at": "2026-10-21T20:43:03Z", "content": 5}]', b'[{"created_at": "0001-01-01T00:00:00+14:00"}]', b"[" * 100_000, b'{"error": "no"}', b"[" + b" " * MOST + b"]"):
                says[0], t[0] = odd, t[0] + 301
                d = feed.get()
                self.assertEqual((d["source"], len(d["posts"]), "Truth Social: " in d["primary_error"]), ("trumpstruth.org archive", 2, True), odd[:40])
            for odd, why in ((RSS.replace(b"<guid>", b"<guid>" + b" " * MOST), "the answer is longer than any list of posts"), (b"", "no XML that can be read"),
                             (RSS.replace(b"</title>", b"&a-name-of-its-own;</title>"), "no XML that can be read"), (b"<rss/>", "no posts in the response")):
                says[1], t[0] = odd, t[0] + 301
                d = feed.get()
                self.assertEqual(len(d["posts"]), 2)
                self.assertRegex(d["error"], rf"^latest refresh failed \(Truth Social: .*; trumpstruth.org archive: {why}\); showing the copy from 2")

    def test_api_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            feed = Posts(opener=lambda req, timeout=None: _Resp(json.dumps(API).encode()), cache_path=Path(tmp) / "p.json")
            d = feed.get()
            self.assertEqual((d["source"], d["posts"][0]["id"]), ("Truth Social", "1"))  # newest first


if __name__ == "__main__":
    unittest.main()
