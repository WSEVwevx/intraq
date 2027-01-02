"""feeds/holdings.py: the six funds' own lists, asked for once a trading day and read. Made-up lists in the two sites' forms, no network."""
import http.client
import io
import json
import socket
import tempfile
import unittest
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

from feeds import holdings as H

NEOS_HEAD = "Date,Account,StockTicker,Cusip,SecurityName,Shares,Price,MarketValue,Weightings,NetAssets,SharesOutstanding,CreationUnits,MoneyMarketFlag"
X_HEAD = "% of Net Assets,Ticker,Name,SEDOL,Market Price ($),Shares Held,Market Value ($)"


def neos(fund="QQQI", day="03/04/2030", options=(("XYZ   300419C00125000", "-4,000"),), more=()):
    rows = [f'{day},{fund},ACME,000000001,"Acme, Inc","3,307,160",$345.67,"$1,143.20",7.56%,"$15.00","299,500","29,950",', *more]
    rows += [f'{day},{fund},"{o}","{o}","an option","{n}",$5.00,"$-750.00",-0.50%,"$15.00","299,500","29,950",' for o, n in options]
    return "\r\n".join(["\ufeff" + NEOS_HEAD, *rows, ""]).encode("utf-8")


def globalx(day="03/04/2030", options=(("XYZ US 04/19/30 C125", '"-7,000.00"'),), fund="QYLD"):
    rows = ['12.90,ACME,ACME INC,B000000,3.50,"1,204.00","4,214.00"', *(f'-2.78,"",{o},"",761.0,{n},"-2,130.00"' for o, n in options), '0.06,"",CASH,"",1.0,"4,196.45","4,196.45"']
    return "\n".join([H.TITLE[fund].upper(), f"Fund Holdings Data as of {day}", X_HEAD, *rows, "Not to be passed on, says the file", ""]).encode()


class Lists(unittest.TestCase):
    def test_both_forms(self):
        self.assertEqual(H.parse("QQQI", neos(options=[("XYZ   300419C00125000", "-4,000"), ("XYZW  300412P00090500", "12")])),
                         {"day": "2030-03-04", "options": [["XYZ", "2030-04-19", "C", 125.0, -4000], ["XYZW", "2030-04-12", "P", 90.5, 12]]})
        self.assertEqual(H.parse("QYLD", globalx(options=[("XYZ US 04/19/30 C125", '"-7,000.00"'), ("XYZ US 04/19/30 P97.5", "5.00"), ("4XYZ 04/30/2030 C99.31", "-46.00")])),
                         {"day": "2030-03-04", "options": [["XYZ", "2030-04-19", "C", 125.0, -7000], ["XYZ", "2030-04-19", "P", 97.5, 5], ["4XYZ", "2030-04-30", "C", 99.31, -46]]})

    def test_a_fund_can_hold_none(self):
        self.assertEqual(H.parse("QYLD", globalx(options=())), {"day": "2030-03-04", "options": []})

    def test_what_is_no_list_is_none(self):
        bond = '03/04/2030,QQQI,912796C31,912796C31,"US BILL 04/19/30","1,000",$99.00,"$99.00",1.00%,"$15.00","299,500","29,950",'
        self.assertEqual(len(H.parse("QQQI", neos(more=[bond]))["options"]), 1)                       # a Treasury bill's number is no option
        for fund, raw, why in [("QQQI", b"<!DOCTYPE html><title>Just a moment</title>", "columns are missing"), ("QQQI", neos("SPYI"), "the list of SPYI"),
                               ("QQQI", (NEOS_HEAD + "\n").encode(), "no holdings"), ("QQQI", neos(more=[neos(day="03/05/2030").decode().splitlines()[1]]), "several dates"),
                               ("QQQI", neos(options=[("XYZ 300419C00125000X", "-1")]), "not known here"), ("QYLD", globalx(options=[("XYZ US 04/19/30 C125 AM", "-1.00")]), "not known here"),
                               ("QYLD", globalx().replace(b"as of", b"from"), "no date"), ("QYLD", globalx(options=[("XYZ US 04/19/30 C125", "-1.50")]), "number of contracts"),
                               ("QYLD", globalx(options=[("XYZ US 04/19/30 C125", "1e999")]), "number of contracts"), ("QYLD", globalx(options=[("XYZ US 04/19/30 C125", "nan")]), "number of contracts"),
                               ("QYLD", globalx(fund="XYLD"), "the list of global x s&p 500"), ("QYLD", globalx().split(b"\n", 1)[1], "the list of fund holdings"), ("QYLD", globalx().split(b"\n", 2)[2], "the list of nobody"),
                               ("QYLD", b"x" * (H.MOST + 1), "longer"), ("QYLD", b"\xff\xfe\x00", "decode")]:
            with self.subTest(why), self.assertRaisesRegex(ValueError, why):
                H.parse(fund, raw)


    def test_what_was_sold_in_a_form_not_known_here_is_not_passed_over(self):
        """Else the list would say that the fund holds none, and its name would be gone without a word."""
        for name in ("XYZ US 04/19/30 CALL 125", "XYZ US PUT 125 APR", "XYZ 04/19/30 125 C", "XYZ 19APR30 125 C", "XYZ 2030-04-19 C125", "XYZ US 04/19/30 c125", "XYZ 04/30 C125"):
            with self.subTest(name), self.assertRaisesRegex(ValueError, "not known here"):
                H.parse("QYLD", globalx(options=[(name, "7.00")]))                                    # bought: its form alone tells
        for n in ("-7.00", '"(7.00)"'):
            with self.subTest(n), self.assertRaisesRegex(ValueError, "not known here"):
                H.parse("QYLD", globalx(options=[("SOMETHING NEW", n)]))                              # sold: whatever it is
        for name in ("CASH", "OTHER PAYABLE & RECEIVABLES", "US DOLLAR"):
            self.assertEqual(H.parse("QYLD", globalx(options=[(name, "-7.00")]))["options"], [], name)
        for name in ("PUTNAM CORP", "CALLAWAY INC", "ACME INC-CL C", "ACME BILL 04/19/30", "ACME 4 15/32 04/19/30"):
            self.assertEqual(H.parse("QYLD", globalx(options=[(name, "7.00")]))["options"], [], name)

    def test_a_row_in_another_form_is_not_passed_over(self):
        with self.assertRaisesRegex(ValueError, "8 columns, not 7"):
            H.parse("QYLD", globalx(options=[("XYZ US 04/19/30 C125", "-7,000.00")]))                 # a number without its quotes
        whole = neos()
        for end in (b"$5.00", b'"an option"'):
            with self.subTest(end), self.assertRaisesRegex(ValueError, "columns, not 13"):
                H.parse("QQQI", whole[:whole.index(end)])                                             # it ends inside a row


class Asking(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.folder, self.now, self.day, self.asked, self.waited = Path(d.name) / "fund_lists", datetime(2030, 3, 5, 12, tzinfo=timezone.utc), date(2030, 3, 4), [], []
        self.says = lambda fund: neos(fund) if H.FUNDS[fund] == H.NEOS else globalx(fund=fund)
        self.x = self.made()

    def made(self):
        return H.FundLists(self.folder, lambda now: self.day, lambda: self.now.timestamp(), self.open, self.waited.append)

    def open(self, req, timeout):
        url = req.full_url
        self.asked.append(url)
        got = self.says(url.split("ticker=")[1] if "ticker=" in url else url.split("/")[-1][:4].upper())
        if isinstance(got, Exception):
            raise got
        return io.BytesIO(got)

    def test_each_once_a_trading_day_and_slowly(self):
        self.x.refresh()
        self.assertEqual([H.address(f, self.day) for f in H.FUNDS], self.asked)
        self.assertEqual({urlsplit(u).hostname for u in self.asked}, {"neosfunds.com", "assets.globalxetfs.com"})
        self.assertTrue(self.asked[-1].endswith("/xyld_full-holdings_20300304.csv"))
        self.assertEqual(self.waited, [10] * 5)
        self.assertEqual((sorted(self.x.lists), self.x.lists["QQQI"]["options"][0][4]), (sorted(H.FUNDS), -4000))
        self.now += timedelta(hours=9)
        self.x.refresh()
        self.assertEqual(len(self.asked), 6)
        self.day, self.now = date(2030, 3, 5), self.now + timedelta(hours=9)
        self.x.refresh()
        self.assertEqual(len(self.asked), 12)

    def test_a_restart_reads_what_was_kept_and_asks_nothing(self):
        self.x.refresh()
        again = self.made()
        again.refresh()
        self.assertEqual((again.lists, len(self.asked)), (self.x.lists, 6))
        kept = list((self.folder / "QYLD").glob("*.csv"))
        self.assertEqual([f.read_bytes() for f in kept], [globalx()])                                # byte for byte
        kept[0].unlink()
        self.assertIn("cannot be read", self.made().state["QYLD"]["error"])

    def test_a_no_is_written_down_and_not_tried_another_way(self):
        ok, no = self.says, lambda fund: urllib.error.HTTPError("u", 403, "Forbidden", {}, None)
        self.x.refresh()
        self.says = no
        for n in range(1, 9):
            self.day, self.now = self.day + timedelta(days=1), self.now + timedelta(days=1)
            self.x.refresh()
            self.x.refresh()
            self.assertEqual(len(self.asked), 6 + 6 * min(n, H.GIVE_UP))                             # once a day, and after five days not at all
        s = self.x.state["QQQI"]
        self.assertEqual((s["error"], s["bad"], s["day"], self.x.lists["QQQI"]["day"]), ("HTTP 403 Forbidden", 5, "2030-03-04", "2030-03-04"))
        (self.folder / "state.json").unlink()
        self.says, self.x = ok, self.made()
        self.x.refresh()
        self.assertEqual((self.x.state["QQQI"]["error"], self.x.state["QQQI"]["bad"]), (None, 0))

    def test_a_page_instead_of_the_list_is_kept_and_the_list_before_stays(self):
        self.x.refresh()
        self.says = lambda fund: b"<html>are you a robot?</html>"
        self.day, self.now = date(2030, 3, 5), self.now + timedelta(days=1)
        self.x.refresh()
        s = self.x.state["SPYI"]
        self.assertIn("what came is no list", s["error"])
        self.assertEqual((s["for"], s["day"], (self.folder / "SPYI" / s["file"]).read_bytes()), ("2030-03-05", "2030-03-04", neos("SPYI")))
        self.assertEqual(len(list((self.folder / "SPYI").glob("*.csv"))), 2)

    def test_an_answer_that_broke_off_is_no_list(self):
        """Python hands over what came without a word when the connection ends early, and the sold call is one of the last rows."""
        whole = globalx()
        for size, chunk in ((b"Content-Length: %d" % len(whole), b""), (b"Transfer-Encoding: chunked", b"%x\r\n" % len(whole))):
            with self.subTest(size):
                self.setUp()
                self.x.refresh()
                self.day, self.now = date(2030, 3, 5), self.now + timedelta(days=1)

                def opener(req, timeout):
                    self.asked.append(req.full_url)
                    sock = mock.Mock(makefile=lambda *a, **k: io.BytesIO(b"HTTP/1.1 200 OK\r\n" + size + b"\r\n\r\n" + chunk + whole[:whole.index(b"-2.78")]))
                    r = http.client.HTTPResponse(sock)
                    r.begin()
                    return r
                self.x.opener = opener
                self.x.refresh()
                self.now += timedelta(hours=3)
                self.x.refresh()
                self.assertEqual((len(self.asked), self.x.lists["QYLD"]["options"][0][4], self.x.state["QYLD"]["bad"]), (12, -7000, 1))
                self.assertRegex(self.x.state["QYLD"]["error"], "^what came broke off after [0-9]+ bytes$")
                self.assertEqual(len(list((self.folder / "QYLD").iterdir())), 1)                      # not kept beside the whole ones

    def test_nothing_is_asked_for_that_could_not_be_written_down(self):
        self.x.refresh()
        self.day, self.now, real = date(2030, 3, 5), self.now + timedelta(days=1), Path.write_text
        full = lambda path, *a, **k: (_ for _ in ()).throw(OSError(28, "No space left on device")) if path.name.startswith("state") else real(path, *a, **k)
        with mock.patch.object(Path, "write_text", full), self.assertLogs("feeds.holdings", "WARNING"):
            self.x.refresh()
            self.made().refresh()
        self.assertEqual((len(self.asked), self.x.state["QYLD"]["error"]), (6, "not asked, nothing can be written down: No space left on device"))
        self.now += timedelta(seconds=H.RETRY_S)
        self.x.refresh()
        self.made().refresh()
        self.assertEqual((len(self.asked), self.x.state["QYLD"]["error"], self.x.lists["QYLD"]["day"]), (12, None, "2030-03-04"))

    def test_a_list_that_could_not_be_kept_does_not_count(self):
        self.folder.mkdir()
        (self.folder / "QYLD").write_text("a file where the lists should lie")
        self.x.refresh()
        again = self.made()
        again.refresh()
        self.assertEqual((len(self.asked), sorted(again.lists)), (6, sorted(set(H.FUNDS) - {"QYLD"})))
        self.assertIn("what came could not be kept: ", again.state["QYLD"]["error"])

    def test_a_state_that_could_not_be_written_after_an_answer_is_written_at_the_next_look(self):
        real, n = Path.replace, []

        def busy(path, to):
            if path.name.startswith("state"):
                n.append(1)
                if len(n) == 12:                                                                      # the last one of the round
                    raise PermissionError(13, "Access is denied")
            return real(path, to)
        with mock.patch.object(Path, "replace", busy), self.assertLogs("feeds.holdings", "WARNING"):
            self.x.refresh()
        self.assertIsNone(json.loads((self.folder / "state.json").read_text(encoding="utf-8"))["XYLD"].get("for"))
        self.x.refresh()
        self.made().refresh()
        self.assertEqual((len(self.asked), self.x.unsaved), (6, None))

    def test_a_state_somebody_wrote_by_hand(self):
        self.x.refresh()
        good = json.loads((self.folder / "state.json").read_text(encoding="utf-8"))
        for text, left in (("[]", 0), ("null", 0), ("{", 0), (json.dumps({**good, "QQQI": None, "ABCD": {"file": "x.csv"}}), 5), (json.dumps({**good, "QQQI": {"file": 5}}), 5)):
            for start in ("", "\ufeff"):                                                              # some editors put a mark before it
                (self.folder / "state.json").write_text(start + text, encoding="utf-8")
                self.assertEqual(len(self.made().lists), left, text[:40])

    def test_without_any_answer_it_asks_again_soon(self):
        self.says = lambda fund: urllib.error.URLError("no network")
        self.x.refresh()
        self.assertIn("no answer", self.x.state["QYLD"]["error"])
        self.now += timedelta(seconds=H.RETRY_S - 1)
        self.assertEqual(self.x.due(), [])
        self.now += timedelta(seconds=1)
        self.assertEqual(self.x.due(), list(H.FUNDS))
        self.assertEqual(json.loads((self.folder / "state.json").read_text(encoding="utf-8"))["QYLD"].get("for"), None)

    def test_a_site_that_hangs_up_is_asked_three_times_that_day(self):
        """A no can come without a word. Without a network here nothing leaves this PC, so that does not count."""
        def day_of(says, looks=20):
            self.says, before = lambda fund: says, len(self.asked)
            for _ in range(looks):
                self.now += timedelta(seconds=H.RETRY_S)
                self.x.refresh()
            self.day += timedelta(days=1)
            return (len(self.asked) - before) / len(H.FUNDS)
        for no in (ConnectionResetError(10054, "reset"), urllib.error.URLError(TimeoutError("timed out")), http.client.RemoteDisconnected("closed")):
            self.assertEqual(day_of(no), H.TRIES, no)
        self.assertEqual((self.x.state["QYLD"]["error"], self.x.state["QYLD"]["bad"]), ("no answer: RemoteDisconnected: closed", 3))
        for no in (urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed")), H.hostswitch.HostOff("switched off"), urllib.error.URLError(OSError(H.errno.ENETUNREACH, "no way"))):
            self.assertEqual(day_of(no), 20, no)
        self.assertEqual((self.x.state["QYLD"]["bad"], day_of(ConnectionResetError()), day_of(ConnectionResetError()), day_of(ConnectionResetError())), (3, 3, 3, 0))      # and after five such days not at all

    def test_the_end_of_the_app_ends_the_round(self):
        self.x.wait = lambda s: True
        self.x.refresh()
        self.assertEqual(len(self.asked), 1)

    def test_an_address_that_moved_to_another_site_is_not_followed(self):
        go = lambda to: H._Stay().redirect_request(urllib.request.Request("https://neosfunds.com/a", headers=H.UA), None, 302, "Found", {}, to)
        self.assertEqual(go("https://www.neosfunds.com/b").full_url, "https://www.neosfunds.com/b")
        for to, said in (("https://other.example/b", "moved to other.example"), ("http://www.neosfunds.com/b", r"moved to neosfunds.com \(http\)"),
                         ("https://some%20words.example/b", r"moved to some \(https\)")):
            with self.assertRaisesRegex(urllib.error.HTTPError, said):
                go(to)

    def test_it_names_neither_the_owner_nor_the_product(self):
        self.assertNotRegex(json.dumps(H.UA), r"(?i)intraq|gex|@|http")


if __name__ == "__main__":
    unittest.main()
