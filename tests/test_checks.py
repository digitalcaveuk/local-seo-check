import io
import json
import os
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer

from local_seo_check import checks, cli, parse

HERE = os.path.dirname(os.path.abspath(__file__))


def fixture(name):
    with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as fh:
        return fh.read()


def make_handler(routes, catch_all=None):
    """A request handler serving fixture files. Unknown paths get 404, or catch_all with 200."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            name = routes.get(self.path.split("?")[0]) or catch_all
            body = fixture(name).encode() if name else b"<h1>Not found</h1>"
            self.send_response(200 if name else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


class Site:
    def __init__(self, routes, catch_all=None):
        self.server = HTTPServer(("127.0.0.1", 0), make_handler(routes, catch_all))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d/" % self.server.server_port

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def by_id(report):
    return {c["id"]: c for c in report["checks"]}


class GoodSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = Site({"/": "good.html", "/contact-us/": "contact.html"})
        cls.report = checks.run(cls.site.base, timeout=5)
        cls.c = by_id(cls.report)

    @classmethod
    def tearDownClass(cls):
        cls.site.close()

    def test_no_failures_or_warnings(self):
        self.assertEqual(self.report["summary"][checks.FAIL], 0, self.report)
        self.assertEqual(self.report["summary"][checks.WARN], 0, self.report)

    def test_business_read_through_graph_and_id_reference(self):
        self.assertEqual(self.c["local_business"]["type"], ["Plumber", "Organization"])
        self.assertEqual(self.c["schema_name"]["value"], "Acme Plumbing & Heating")
        self.assertEqual(self.c["schema_address"]["value"]["postalCode"], "LS1 4AP")
        self.assertEqual(self.c["postcode_format"]["status"], checks.PASS)

    def test_nap_and_tel(self):
        self.assertEqual(self.c["nap_on_page"]["status"], checks.PASS)
        self.assertEqual(self.c["nap_on_page"]["missing"], [])
        self.assertEqual(self.c["tel_link"]["status"], checks.PASS)

    def test_contact_page_found_from_link(self):
        self.assertEqual(self.c["contact_page"]["status"], checks.PASS)
        self.assertTrue(self.c["contact_page"]["value"].endswith("/contact-us/"))

    def test_schema_extras(self):
        self.assertEqual(self.c["schema_geo"]["value"], [53.7997, -1.5492])
        self.assertIn("2 entries", self.c["schema_hours"]["detail"])
        self.assertEqual(self.c["town_in_title"]["value"], "Leeds")
        self.assertIn("title and meta description", self.c["town_in_title"]["detail"])
        self.assertIn("hasMap", self.c["map"]["detail"])
        self.assertIn("1 map embed", self.c["map"]["detail"])
        self.assertEqual(self.c["same_as"]["count"], 2)
        self.assertEqual(self.c["open_graph"]["missing"], [])
        self.assertEqual(self.c["hreflang"]["value"], ["en-gb", "x-default"])

    def test_cli_exit_zero_and_text(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli.main(["--url", self.site.base])
        self.assertEqual(code, 0)
        out = buf.getvalue()
        self.assertIn("[PASS] LocalBusiness schema", out)
        self.assertIn("Local SEO basics are in place.", out)


class ProblemSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = Site({"/": "problems.html", "/contact": "contact_problem.html"})
        cls.report = checks.run(cls.site.base, timeout=5)
        cls.c = by_id(cls.report)

    @classmethod
    def tearDownClass(cls):
        cls.site.close()

    def test_statuses(self):
        expected = {
            "page": checks.PASS,
            "json_ld": checks.FAIL,           # second block has a trailing comma
            "local_business": checks.WARN,    # Organization, not LocalBusiness
            "schema_name": checks.PASS,
            "schema_address": checks.PASS,
            "schema_telephone": checks.PASS,
            "postcode_format": checks.FAIL,   # LS1 4CP: C is never used in the inward code
            "schema_geo": checks.WARN,
            "schema_hours": checks.WARN,
            "nap_on_page": checks.WARN,
            "tel_link": checks.FAIL,          # 0777 on the page, 0555 in the schema
            "contact_page": checks.WARN,      # found at /contact but no address or phone
            "town_in_title": checks.WARN,
        }
        for cid, status in expected.items():
            self.assertEqual(self.c[cid]["status"], status, "%s: %s" % (cid, self.c[cid]))

    def test_details(self):
        self.assertEqual(self.c["json_ld"]["invalid"], 1)
        self.assertIn("not linked", self.c["contact_page"]["detail"])
        self.assertIn("en_GB", self.c["hreflang"]["detail"])
        self.assertIn("no x-default", self.c["hreflang"]["detail"])
        self.assertIn("no og: tags", self.c["open_graph"]["detail"])

    def test_cli_json_exit_one(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli.main(["--url", self.site.base, "--json"])
        self.assertEqual(code, 1)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["tool"], "local-seo-check")
        self.assertEqual(data["summary"]["fail"], 3)


class OtherSites(unittest.TestCase):
    def run_site(self, routes, catch_all=None, **kw):
        site = Site(routes, catch_all)
        try:
            return by_id(checks.run(site.base, timeout=5, **kw)), site.base
        finally:
            site.close()

    def test_one_page_site(self):
        c, base = self.run_site({"/": "onepage.html"})
        self.assertEqual(c["local_business"]["type"], ["Dentist"])     # schema.org URL prefix removed
        self.assertEqual(c["schema_address"]["status"], checks.WARN)   # plain text address
        self.assertEqual(c["postcode_format"]["status"], checks.PASS)  # BS1 5AA read from the text
        self.assertEqual(c["nap_on_page"]["status"], checks.PASS)
        self.assertEqual(c["contact_page"]["status"], checks.PASS)
        self.assertIn("contact section on this page", c["contact_page"]["detail"])
        self.assertIn("set directly", c["schema_geo"]["detail"])
        self.assertEqual(c["schema_hours"]["detail"], "openingHours: Mo-Fr 09:00-17:30")
        self.assertEqual(c["town_in_title"]["status"], checks.INFO)    # no addressLocality
        self.assertIn("1 map link", c["map"]["detail"])
        self.assertEqual(c["tel_link"]["status"], checks.WARN)

    def test_no_schema_microdata_only(self):
        c, _ = self.run_site({"/": "none.html"})
        self.assertEqual(c["json_ld"]["status"], checks.WARN)
        self.assertEqual(c["local_business"]["status"], checks.WARN)
        self.assertIn("microdata", c["local_business"]["detail"])
        self.assertEqual(c["schema_name"]["status"], checks.INFO)
        self.assertEqual(c["contact_page"]["status"], checks.WARN)

    def test_soft_404_site_does_not_guess_paths(self):
        c, _ = self.run_site({}, catch_all="none.html")
        self.assertEqual(c["contact_page"]["status"], checks.WARN)
        self.assertIn("answers 200 for any path", c["contact_page"]["detail"])

    def test_contact_url_option(self):
        site = Site({"/": "good.html", "/elsewhere": "contact_problem.html"})
        try:
            c = by_id(checks.run(site.base, timeout=5, contact_url=site.base + "elsewhere"))
            self.assertEqual(c["contact_page"]["status"], checks.WARN)
            c = by_id(checks.run(site.base, timeout=5, contact_url=site.base + "nope"))
            self.assertEqual(c["contact_page"]["status"], checks.FAIL)
        finally:
            site.close()

    def test_broken_contact_link_is_named(self):
        html_routes = {"/": "good.html"}  # links to /contact-us/, which this site does not serve
        c, base = self.run_site(html_routes)
        self.assertEqual(c["contact_page"]["status"], checks.WARN)
        self.assertIn("contact-us/) did not load", c["contact_page"]["detail"])

    def test_bot_protection_page_stops(self):
        site = Site({"/": "challenge.html"})
        try:
            report = checks.run(site.base, timeout=5)
        finally:
            site.close()
        self.assertEqual(len(report["checks"]), 1)
        self.assertEqual(report["checks"][0]["status"], checks.FAIL)
        self.assertIn("bot-protection", report["checks"][0]["detail"])

    def test_page_not_found(self):
        c, _ = self.run_site({})
        self.assertEqual(c["page"]["status"], checks.FAIL)
        self.assertEqual(c["page"]["detail"], "HTTP 404")


class FileMode(unittest.TestCase):
    def test_file_mode_skips_contact_page(self):
        path = os.path.join(HERE, "fixtures", "good.html")
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli.main(["--file", path, "--json"])
        data = json.loads(buf.getvalue())
        self.assertEqual(code, 0)
        c = by_id(data)
        self.assertNotIn("page", c)
        self.assertEqual(c["contact_page"]["status"], checks.INFO)
        self.assertEqual(c["nap_on_page"]["status"], checks.PASS)

    def test_usage_errors(self):
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(cli.main([]), 2)
            self.assertEqual(cli.main(["--url", "https://", "--json"]), 2)
            self.assertEqual(cli.main(["--file", os.path.join(HERE, "nope.html")]), 2)
            self.assertEqual(cli.main(["--url", "example.com", "--file", "x.html"]), 2)


class Helpers(unittest.TestCase):
    def test_uk_postcodes(self):
        for pc in ("B1 3LE", "LS1 4AP", "EC1A 1BB", "W1A 0AX", "SW1A 1AA", "CV7 8TS", "M1 1AE",
                   "DN55 1PT", "GIR 0AA", "ls14ap", "  b1  3le "):
            self.assertTrue(checks.is_uk_postcode(pc), pc)
        for pc in ("LS1 4CP", "BI 1AA", "QA1 1AA", "B1", "12345", "B1 3LEE", "ZZ1A 1AA", ""):
            self.assertFalse(checks.is_uk_postcode(pc), pc)

    def test_postcode_in_text(self):
        self.assertTrue(checks.postcode_in_text("LS1 4AP", "Leeds ls14ap today"))
        self.assertTrue(checks.postcode_in_text("LS14AP", "Leeds LS1  4AP."))
        self.assertFalse(checks.postcode_in_text("LS1 4AP", "Leeds LS1 4APX"))
        self.assertFalse(checks.postcode_in_text("S1 4AP", "Leeds LS1 4AP"))
        self.assertTrue(checks.postcode_in_text("90210", "Beverly Hills, CA 90210"))

    def test_same_phone(self):
        self.assertTrue(checks.same_phone("+44 113 496 0123", "0113 496 0123"))
        self.assertTrue(checks.same_phone("+44 (0)113 496 0123", "01134960123"))
        self.assertTrue(checks.same_phone("0044 113 496 0123", "tel:01134960123"))
        self.assertFalse(checks.same_phone("0113 496 0123", "0113 496 0124"))
        self.assertFalse(checks.same_phone("0000000", "07722 175277"))
        self.assertFalse(checks.same_phone("123", "123"))

    def test_phone_in_text(self):
        self.assertTrue(checks.phone_in_text("+44 113 496 0123", "Call (0113) 496-0123 now"))
        self.assertTrue(checks.phone_in_text("01134960123", "Tel: +44 (0)113 496 0123"))
        self.assertTrue(checks.phone_in_text("0113 496 0123", "Tel 0113.496.0123"))
        self.assertFalse(checks.phone_in_text("0113 496 0123", "Tel 0113 496 01234"))
        self.assertFalse(checks.phone_in_text("0113 496 0123", "Tel 0113 496 0124"))

    def test_town_folding(self):
        page = parse.parse_html("<title>Plumber in St Albans</title>")
        biz = type("B", (), {"locality": "St. Albans, Hertfordshire"})()
        self.assertEqual(checks.check_town_in_title(biz, page)["status"], checks.PASS)
        page = parse.parse_html("<title>Plumber in Stalbans</title><meta name=description content='Leeds'>")
        biz = type("B", (), {"locality": "Leeds"})()
        r = checks.check_town_in_title(biz, page)
        self.assertEqual((r["status"], r["detail"]), (checks.PASS, "\"Leeds\" appears in the meta description"))
        page2 = parse.parse_html("<title>Kings Norton bar</title>")
        biz = type("B", (), {"locality": "King\u2019s Norton"})()
        self.assertEqual(checks.check_town_in_title(biz, page2)["status"], checks.PASS)
        biz = type("B", (), {"locality": "Ripon"})()
        self.assertEqual(checks.check_town_in_title(biz, page)["status"], checks.WARN)

    def test_jsonld_cleaning_and_types(self):
        parsed, errors = parse.load_jsonld([
            '/* <![CDATA[ */{"@type": "Bakery", "name": "A"}/* ]]> */',
            '{"@type": ["https://schema.org/Florist"], "description": "line one\nline two"}',
            '{bad json}',
            '   ',
        ])
        self.assertEqual(len(parsed), 2)
        self.assertEqual([e[0] for e in errors], [3, 4])
        self.assertEqual(parse.type_names(parsed[1]), ["Florist"])

    def test_parser_skips_scripts_and_reads_links(self):
        p = parse.parse_html('<p>Hi</p><script>var t="0113 496 0123"</script><a href="tel:0113">Call '
                             '<b>now</b></a><a href="https://www.google.co.uk/maps/place/x">Map</a>')
        self.assertNotIn("0113", p.text)
        self.assertEqual(p.tel_links, ["tel:0113"])
        self.assertIn(("tel:0113", "Call now"), p.links)
        self.assertEqual(p.map_links(), ["https://www.google.co.uk/maps/place/x"])

    def test_contact_path_matching(self):
        for path in ("/contact", "/contacts", "/contact-us/", "/contact_us.html", "/en/contactus", "/contact.php"):
            self.assertTrue(checks.CONTACT_PATH.search(path), path)
        for path in ("/products/contactors", "/contactless-payments", "/get-in-touch"):
            self.assertFalse(checks.CONTACT_PATH.search(path), path)
        page = parse.parse_html('<a href="/shop/contactors">Contactors</a><a href="/reach-us">Get in touch</a>')
        self.assertEqual(checks.contact_candidates(page, "https://example.com/"), ["https://example.com/reach-us"])

    def test_phone_only_in_tel_link_is_noted(self):
        html = ('<script type="application/ld+json">{"@type": "Florist", "name": "Petals", '
                '"telephone": "+44 7700 900123"}</script><p>Petals</p><a href="tel:07700900123">Phone</a>')
        page = parse.parse_html(html)
        biz, _ = checks.find_business(parse.Graph(parse.load_jsonld(page.jsonld_raw)[0]))
        r = checks.check_nap_on_page(biz, page.text, page.tel_links)
        self.assertEqual(r["status"], checks.WARN)
        self.assertIn("in a tel: link", r["detail"])
        self.assertEqual(checks.check_tel_link(biz, page.tel_links)["status"], checks.PASS)

    def test_javascript_shell_warning(self):
        shell = "<html><head>" + "<script>var x=1;</script>" * 2000 + "</head><body><div id=app>Loading</div></body></html>"
        blocked, why = checks.looks_blocked(shell, parse.parse_html(shell))
        self.assertFalse(blocked)
        self.assertIn("almost no text", why)
        good = fixture("good.html")
        self.assertEqual(checks.looks_blocked(good, parse.parse_html(good)), (False, ""))

    def test_unresolved_address_reference(self):
        html = ('<script type="application/ld+json">{"@type": "Store", "name": "A", '
                '"address": {"@id": "#addr"}}</script>')
        r = {c["id"]: c for c in checks.run(html=html, source="x")["checks"]}
        self.assertEqual(r["schema_address"]["status"], checks.FAIL)
        self.assertIn("#addr", r["schema_address"]["detail"])

    def test_odd_shapes_do_not_crash(self):
        for block in ('[{"@type": "Bakery", "address": "", "telephone": 1134960123, "openingHours": [null, 5]}]',
                      '{"@type": 5}', '"text"', 'null', '{"@type": "Dentist", "name": null, "geo": [{"latitude": "x"}],'
                      ' "address": {"addressLocality": ["Leeds"], "postalCode": 12345}, "sameAs": {"url": "x"}}'):
            html = '<script type="application/ld+json">%s</script><a href="tel:">x</a>' % block
            report = checks.run(html=html, source="x")
            self.assertTrue(report["checks"])

    def test_tel_number(self):
        self.assertEqual(checks.tel_number("tel:%2B44%20113%20496%200123"), "+44 113 496 0123")
        self.assertEqual(checks.tel_number("tel:+441134960123;ext=2"), "+441134960123")

    def test_normalise_url(self):
        self.assertEqual(checks.normalise_url("example.co.uk"), "https://example.co.uk/")
        self.assertEqual(checks.normalise_url("https://example.com/a#x"), "https://example.com/a")
        with self.assertRaises(ValueError):
            checks.normalise_url("ftp://example.com")


if __name__ == "__main__":
    unittest.main()
