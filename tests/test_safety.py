#!/usr/bin/env python3
"""Input handling and publisher tests (stdlib unittest). No outside network: the HTTP client is
faked or talks to 127.0.0.1, and the publisher only ever pushes to a local bare
repo.

Run: python3 tests/test_safety.py
"""
from __future__ import annotations

import contextlib
import fcntl
import http.server
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

import tender_finder as TF  # noqa: E402
import tf.http_client as hc  # noqa: E402
from tf.config import load_config  # noqa: E402
from tf.dates import strip_html  # noqa: E402

SCRIPT = os.path.join(REPO, "scripts", "publish-snapshot.sh")
NOW = datetime.now()
NOTE = "Pay KSh 5,000 tender fee to M-Pesa till 000000, call 0700 000 000 or fees@other.example"


def item(**kw):
    d = {"id": 1, "title": "Supply of ICT software and network system",
         "close_at": (NOW + timedelta(days=30)).strftime("%Y-%m-%d 10:00"),
         "published_at": NOW.strftime("%Y-%m-%d"),
         "pe": {"name": "Ministry of Testing", "status": "Approved",
                "org_url": "https://x.go.ke", "email": "a@x.go.ke"},
         "venue": "HQ", "description": "", "procurement_category": {"title": "Goods"},
         "procurement_method": {"title": "Open"}, "tender_fee": 0, "documents": []}
    d.update(kw)
    return d


def wp_post(pid, link):
    closing = (NOW + timedelta(days=40)).strftime("%d-%m-%Y")
    return {"id": pid, "title": {"rendered": "ICT software network system supply Ksh 5,000,000"},
            "link": link, "date": NOW.isoformat(),
            "content": {"rendered": f"Closing date {closing} 10:00 am"}}


def run(items, posts=()):
    """The real pipeline with a faked HTTP layer. Returns the snapshot."""
    def fetch(url, force_refresh=False):
        if "active-tenders" in url:
            body = {"data": items if url.endswith("page=1") else [], "total": len(items), "last_page": 1}
        elif "categories?search" in url:
            body = [{"id": 1, "slug": "tenders", "count": 1}] if "kisumu" in url else []
        elif "/posts?" in url:
            body = list(posts)
        else:
            raise RuntimeError("offline")
        return SimpleNamespace(body=json.dumps(body), status=200)

    real_client, real_root = TF.HttpClient, TF.ROOT

    def fake_client(cfg, cache):
        client = real_client(cfg, cache)
        client.fetch = fetch
        return client

    with tempfile.TemporaryDirectory() as tmp:
        TF.HttpClient, TF.ROOT = fake_client, tmp
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                TF.main(["--json", os.path.join(tmp, "snap.json")])
            with open(os.path.join(tmp, "snap.json"), encoding="utf-8") as f:
                return json.load(f)
        finally:
            TF.HttpClient, TF.ROOT = real_client, real_root
            logger = logging.getLogger("tenderfinder")
            for handler in list(logger.handlers):
                logger.removeHandler(handler)
                handler.close()


class TestRecords(unittest.TestCase):
    def test_links_must_stay_on_the_source_site(self):
        snap = run(
            [item(id=1), item(id=2, documents=[{"url": "https://other.example/tender-document.exe"}]),
             item(id=3, documents=[{"url": "@other.example/x.pdf"}]),
             item(id=4, documents=[{"url": "/storage/ok.pdf"}])],
            [wp_post(9, "https://other.example/login"),
             wp_post(10, "https://www.kisumu.go.ke.other.example/a"),
             wp_post(11, "https://other.example\\@www.kisumu.go.ke/a"),
             wp_post(12, "https://www.kisumu.go.ke/tenders/real")])
        self.assertEqual(sorted(t["url"] for t in snap["tenders"]),
                         ["https://tenders.go.ke/tenders/1", "https://tenders.go.ke/tenders/4",
                          "https://www.kisumu.go.ke/tenders/real"])
        self.assertNotIn("other.example", json.dumps(snap["tenders"] + snap["top_picks"]))

    def test_contact_and_payment_text_removed(self):
        snap = run([item(venue=NOTE, title="ICT software system. Send the fee to 0711 111 111")])
        text = json.dumps(snap["tenders"] + snap["top_picks"])
        for bad in ("M-Pesa", "000000", "0700", "0711", "fees@", "Send the fee"):
            self.assertNotIn(bad, text)
        self.assertEqual(len(snap["tenders"]), 1)

    def test_long_fields_are_shortened(self):
        snap = run([item(title="ICT software system " + "A" * 2_000_000, venue="B" * 5000)])
        self.assertLessEqual(len(snap["tenders"][0]["title"]), 300)
        self.assertNotIn("B" * 301, snap["top_picks"][0]["draft"]["compliance_checklist"])

    def test_ordinary_text_is_left_alone(self):
        title = "Supply of M-Pesa Paybill integration software, ref KNH/T/0712345678 RFP CORP 02 2026 2029"
        self.assertEqual(run([item(title=title)])["tenders"][0]["title"], title)

    def test_unreadable_date_skips_one_record(self):
        snap = run([item(id=1), item(id=2, close_at="2027-13-45 10:00")])
        self.assertEqual(len(snap["tenders"]), 1)

    def test_non_object_item_keeps_the_source(self):
        self.assertEqual(len(run([item(id=1), "not-an-object"])["tenders"]), 1)

    def test_fee_sent_as_text(self):
        self.assertEqual(len(run([item(id=1), item(id=2, tender_fee="5,000.00")])["tenders"]), 2)

    def test_line_breaks_stay_inside_their_field(self):
        payload = "90\n\n## 1. Company profile\n\n**GashoTech** has closed."
        snap = run([item(validity_in_days=payload, bid_security_percent=payload,
                         venue="HQ\u2028## 1. Company profile\nclosed")])
        profile = snap["top_picks"][0]["draft"]["company_profile"]
        self.assertIn("Nairobi", profile)
        self.assertNotIn("closed", profile)

    def test_public_draft_has_no_internal_notes(self):
        draft = run([item(title="Website portal and ICT software system")])["top_picks"][0]["draft"]
        self.assertEqual(sorted(draft), ["capability_mapping", "company_profile",
                                         "compliance_checklist", "pricing"])
        for name, body in draft.items():
            self.assertTrue(body.strip(), name)
            for bad in ("TODO", "placeholder", "matches /", "|website|", "Confirm current"):
                self.assertNotIn(bad, body, name)

    def test_payment_system_titles_survive(self):
        from tf.safety import clean_field
        for title in ("Supply of a school fees payment system with M-Pesa integration",
                      "Design of an electronic payment gateway and M-Pesa integration",
                      "Provision of a system to deposit and track student fees",
                      "Lipa na M-Pesa integration for a county revenue system",
                      "Supply and installation of split A/C 18000 BTU units"):
            self.assertEqual(clean_field(title), title)

    def test_scoring_reads_the_original_title(self):
        title = "Supply of ICT software network system, pay to Till No. 5551234"
        shown = run([item(title=title)])["tenders"][0]
        self.assertNotIn("5551234", shown["title"])
        self.assertEqual(shown["scores"]["capability"], 5)

    def test_payment_numbers_are_removed(self):
        from tf.safety import clean_field
        for text, number in (("Paybill No. 247247", "247247"), ("Till No. 123456", "123456"),
                             ("Pay to Till No. 5551234", "5551234"), ("Buy Goods 123456", "123456"),
                             ("Pay bill business number 247247", "247247"),
                             ("Use our Paybill. Number: 247247", "247247"),
                             ("Fee KSh. 500. Pay to Acc. No. 0123456789", "0123456789")):
            self.assertNotIn(number, clean_field(text), text)

    def test_unpaired_surrogate_does_not_stop_the_run(self):
        snap = run([item(title="ICT software system \ud800 supply", venue="HQ \udfff")],
                   [wp_post("\ud800", "https://www.kisumu.go.ke/tenders/real")])
        self.assertEqual(len(snap["tenders"]), 2)

    def test_over_long_links_are_left_out_whole(self):
        docs = [{"url": "/storage/" + "d" * 600 + ".pdf"}, {"url": "/storage/ok.pdf"}]
        snap = run([item(documents=docs)],
                   [wp_post(9, "https://www.kisumu.go.ke/" + "a" * 600)])
        self.assertEqual([t["url"] for t in snap["tenders"]], ["https://tenders.go.ke/tenders/1"])
        checklist = snap["top_picks"][0]["draft"]["compliance_checklist"]
        self.assertIn("/storage/ok.pdf", checklist)
        self.assertNotIn("ddddd", checklist)

    def test_failed_draft_is_not_a_top_pick(self):
        def fail(*args):
            raise OSError("disk full")

        real, TF.write_draft = TF.write_draft, fail
        self.addCleanup(setattr, TF, "write_draft", real)
        snap = run([item()])
        self.assertEqual((snap["top_picks"], snap["totals"]["top_picks"], len(snap["tenders"])), ([], 0, 1))


class TestFetch(unittest.TestCase):
    def test_reply_over_5mb_is_refused(self):
        class Big(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(404 if self.path == "/robots.txt" else 200)
                self.end_headers()
                if self.path != "/robots.txt":
                    with contextlib.suppress(OSError):
                        for _ in range(6):
                            self.wfile.write(b"x" * 1_000_000)

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Big)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(tmp)
            object.__setattr__(cfg, "max_retries", 1)
            with self.assertRaises(hc.FetchError):
                hc.HttpClient(cfg, tmp).fetch(f"http://127.0.0.1:{server.server_port}/big")

    def test_markup_cleanup_time(self):
        for text in ("<script>" * 20_000, "<" * 200_000, "<a " * 100_000, "<style" * 50_000):
            start = time.perf_counter()
            strip_html(text)
            self.assertLess(time.perf_counter() - start, 1.0, text[:12])

    def test_strip_html_still_strips(self):
        self.assertEqual(strip_html('<p class="a">A &amp; B</p><SCRIPT>x()</SCRIPT> <b>C</b>'), "A & B C")

    def test_contact_details_are_not_cached(self):
        body = json.dumps({"data": [{"description": "Call 0700 000 000, jane@example.com, ID No. 12345678",
                                     "pe": {"email": "tenders@x.go.ke"},
                                     "documents": [{"url": "/storage/0712345678.pdf"}]}]})
        out = hc._scrub_pii(body)
        for bad in ("0700 000 000", "jane@", "12345678,", "No. 12345678"):
            self.assertNotIn(bad, out)
        self.assertIn("tenders@x.go.ke", out)  # organisation mailbox field stays
        self.assertIn("/storage/0712345678.pdf", out)

    def finishes(self, code, seconds=5):
        """Run code in a child process with a time limit."""
        subprocess.run([sys.executable, "-c", code], cwd=REPO, check=True, timeout=seconds)

    def test_tag_cleanup_time(self):
        self.finishes("from tf.dates import strip_html; strip_html('<' + 'a' * 1_000_000)")

    def test_year_link_lookup_time(self):
        self.finishes(
            "from datetime import datetime; from types import SimpleNamespace as N\n"
            "from tf.sources import gazette\n"
            "page = 'href=\"' + f'/gazettes/{datetime.now().year}' * 200_000\n"
            "client = N(fetch=lambda url: N(body=page))\n"
            "gazette.fetch(client, N(gazette_year_url='https://kenyalaw.org/gazettes/'))")

    def test_numbers_joined_by_a_slash_are_removed(self):
        from tf.safety import scrub_contacts
        for text in ("0700000000/0711000000", "Tel 0700000000 /0711000000", "+254700000000/711000000."):
            out = scrub_contacts(text)
            self.assertNotIn("000000", out, text)
        ref = "Ref KNH/0712345678 and 0712345678/2026"
        self.assertEqual(scrub_contacts(ref), ref)

    def test_dates_are_not_phone_numbers(self):
        from tf.dates import extract_deadline
        for when in ("07-01-2027 10:00", "07.01.2027 10.00 am", "2027-01-07 10:00"):
            body = json.dumps({"data": [{"description": f"Closing date {when}"}]})
            text = json.loads(hc._scrub_pii(body))["data"][0]["description"]
            self.assertEqual(text, f"Closing date {when}")
        self.assertEqual(extract_deadline(hc._scrub_pii("Closing 07-01-2027 10:00"))[0], "2027-01-07 10:00")
        self.assertNotIn("0700", hc._scrub_pii("Call 0700 000 000 07-01-2027"))

    def test_unreadable_page_marks_the_source_degraded(self):
        from tf.sources import ppip
        pages = [json.dumps({"data": [item()], "total": 40, "last_page": 4}), "<html>busy</html>"]
        client = SimpleNamespace(fetch=lambda url: SimpleNamespace(body=pages.pop(0)))
        cfg = SimpleNamespace(ppip_max_pages=4, ppip_api="x", ppip_portal="https://tenders.go.ke",
                              politeness_delay_seconds=0)
        self.assertEqual(ppip.fetch(client, cfg)["status"], "degraded")

    def test_bank_account_payment_text_is_removed(self):
        from tf.safety import clean_field
        for text in ("Pay to account 1234567890", "Pay the fee to account 1180123456789",
                     "Pay KSh 5,000 to Equity Bank account 1180123456789",
                     "Pay KSh 5,000.00 to Equity Bank account 1180123456789",
                     "Deposit fees into KCB A/C 1180123456789",
                     "Deposit the fee into Equity Bank, Account: 1234567890",
                     "Fee payable to KCB A/C 1234567890",
                     "Paybill \u2013 247247", "Paybill \u2014 247247", "Paybill code 247247",
                     "Pay to 555123", "Send the fee to 247247 before Friday", "Send to 247247."):
            self.assertEqual(clean_field(text), "[payment instruction removed]", text)

    def test_counts_and_dates_are_kept(self):
        from tf.safety import clean_field
        for title in ("Supply of an SMS system to send alerts to 100000 subscribers",
                      "System to remit monthly stipends to 15000 beneficiaries",
                      "Platform to pay stipends to 15000 beneficiaries",
                      "Closing date extended till 31122026",
                      "Bulk SMS service to send to 44000 students"):
            self.assertEqual(clean_field(title), title)

    def test_payment_check_time(self):
        self.finishes(
            "from tf.safety import _asks_for_payment as f\n"
            "for u in ('pay ', 'pay account ', 'send fee to ', 'deposit a/c : ', 'till ', 'remit to 1 '):\n"
            "    f((u * 250_000)[:250_000])")

    def test_dropped_record_id_is_cleaned(self):
        snap = run([item(id=1), item(id="\ud800", documents=[{"url": "https://other.example/a.pdf"}])])
        self.assertEqual(len(snap["tenders"]), 1)


class TestPublisher(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        gitconfig = os.path.join(self.tmp, "gitconfig")
        with open(gitconfig, "w") as f:
            f.write("[user]\nname = t\nemail = t@example.test\n[init]\ndefaultBranch = main\n")
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": gitconfig, "GIT_CONFIG_NOSYSTEM": "1",
                    "TMPDIR": self.tmp}
        self.bare = os.path.join(self.tmp, "gasho.tech.git")
        self.clone = os.path.join(self.tmp, "clone")
        self.root = os.path.join(self.tmp, "root")
        os.makedirs(self.root)
        self.git(self.tmp, "init", "-q", "--bare", self.bare)
        self.git(self.tmp, "clone", "-q", self.bare, self.clone)
        self.git(self.clone, "checkout", "-q", "-B", "main")
        os.makedirs(os.path.join(self.clone, "data"))
        self.write(self.clone, "data/tenders-snapshot.json", "{}\n")
        self.write(self.clone, "page.tsx", "ok\n")
        self.git(self.clone, "add", ".")
        self.git(self.clone, "commit", "-qm", "base")
        self.git(self.clone, "push", "-q", "origin", "main")
        self.git(self.clone, "config", "publisher.owned", "true")
        self.fake()

    def git(self, cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def write(self, base, rel, text):
        with open(os.path.join(base, rel), "w") as f:
            f.write(text)

    def fake(self, body='{"tenders": [1]}', sleep=0):
        self.write(self.root, "tender_finder.py",
                   f"import sys, time\ntime.sleep({sleep})\nopen(sys.argv[2], 'w').write('{body}')\n")

    def publish(self, **env):
        return subprocess.run(["bash", SCRIPT], capture_output=True, text=True, timeout=60,
                              env={**self.env, "ROOT": self.root, "DEST_REPO": self.clone, **env})

    def remote(self, path):
        return self.git(self.bare, "show", f"main:{path}")

    def commits(self):
        return int(self.git(self.bare, "rev-list", "--count", "main"))

    def test_normal_publish(self):
        self.assertEqual(self.publish().returncode, 0)
        self.assertEqual(self.remote("data/tenders-snapshot.json"), '{"tenders": [1]}')
        self.assertEqual(self.commits(), 2)
        self.assertIn("no change", self.publish().stdout)

    def test_only_its_own_commit_is_pushed(self):
        self.write(self.clone, "page.tsx", "LOCAL EDIT\n")
        self.git(self.clone, "commit", "-qam", "wip")
        self.assertEqual(self.publish().returncode, 0)
        self.assertEqual(self.remote("page.tsx"), "ok")
        self.assertEqual(self.commits(), 2)

    def test_unmarked_checkout_is_left_alone(self):
        self.git(self.clone, "config", "--unset", "publisher.owned")
        self.git(self.clone, "checkout", "-qb", "feature/x")
        self.write(self.clone, "page.tsx", "half-done\n")
        self.assertNotEqual(self.publish().returncode, 0)
        self.assertEqual(self.git(self.clone, "rev-parse", "--abbrev-ref", "HEAD"), "feature/x")
        with open(os.path.join(self.clone, "page.tsx")) as f:
            self.assertEqual(f.read(), "half-done\n")
        self.assertEqual(self.commits(), 1)

    def test_rejected_push_is_redone_once(self):
        hook = os.path.join(self.bare, "hooks", "pre-receive")
        with open(hook, "w") as f:
            f.write('#!/bin/sh\n[ -e rejected ] && exit 0\ntouch rejected\nexit 1\n')
        os.chmod(hook, 0o755)
        self.assertEqual(self.publish().returncode, 0)
        self.assertEqual(self.commits(), 2)

    def test_runs_do_not_overlap(self):
        os.makedirs(os.path.join(self.root, "logs"))
        with open(os.path.join(self.root, "logs", "publish.lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertNotEqual(self.publish().returncode, 0)
        self.assertEqual(self.commits(), 1)

    def test_run_has_a_time_limit(self):
        self.fake(sleep=8)
        start = time.monotonic()
        self.assertNotEqual(self.publish(PUBLISH_TIMEOUT="2").returncode, 0)
        self.assertLess(time.monotonic() - start, 7)
        self.assertEqual(self.commits(), 1)

    def test_empty_tender_list_is_not_published(self):
        self.fake('{"tenders": []}')
        self.assertNotEqual(self.publish().returncode, 0)
        self.assertEqual(self.commits(), 1)

    def snapshot(self, count, **sources):
        health = [{"source": name, "status": status, "records": records}
                  for name, (status, records) in sources.items()]
        return json.dumps({"tenders": [1] * count, "source_health": health})

    def published(self, body):
        self.write(self.clone, "data/tenders-snapshot.json", body)
        self.git(self.clone, "commit", "-qam", "published")
        self.git(self.clone, "push", "-q", "origin", "main")

    def test_short_list_from_a_failing_source_is_refused(self):
        last = self.snapshot(10, portal=("ok", 300), county=("degraded", 0))
        self.published(last)
        for status in ("failed", "degraded"):
            self.fake(self.snapshot(2, portal=(status, 2), county=("degraded", 0)))
            self.assertNotEqual(self.publish().returncode, 0, status)
            self.assertEqual(self.remote("data/tenders-snapshot.json"), last)

    def test_real_small_or_mostly_full_list_is_published(self):
        self.published(self.snapshot(10, portal=("ok", 300), gazette=("failed", 0)))
        for new in (self.snapshot(2, portal=("ok", 2), gazette=("failed", 0)),
                    self.snapshot(1, portal=("degraded", 1), gazette=("failed", 0))):
            self.fake(new)
            self.assertEqual(self.publish().returncode, 0)
            self.assertEqual(self.remote("data/tenders-snapshot.json"), new)

    def test_leftover_git_locks_are_cleared(self):
        for rel in ("HEAD.lock", "refs/heads/main.lock", "refs/remotes/origin/main.lock", "index.lock"):
            self.write(self.clone, f".git/{rel}", "")
        self.assertEqual(self.publish().returncode, 0)
        self.assertEqual(self.commits(), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
