"""Command line interface for local-seo-check."""

import argparse
import json
import os
import sys

from . import __version__
from .checks import FAIL, INFO, PASS, WARN, run

MARK = {PASS: "PASS", WARN: "WARN", FAIL: "FAIL", INFO: "INFO"}
COLOUR = {PASS: "\033[32m", WARN: "\033[33m", FAIL: "\033[31m", INFO: "\033[36m"}
RESET = "\033[0m"


def _use_colour(stream):
    return stream.isatty() and os.environ.get("NO_COLOR") is None and os.environ.get("TERM") != "dumb"


def format_text(report, colour=False):
    lines = ["local-seo-check %s  %s" % (report["version"], report["url"])]
    if report.get("final_url") and report["final_url"] != report["url"]:
        lines.append("final URL: %s" % report["final_url"])
    lines.append("checked at %s" % report["checked_at"])
    lines.append("")
    width = max(len(c["label"]) for c in report["checks"])
    for c in report["checks"]:
        mark = "[%s]" % MARK[c["status"]]
        if colour:
            mark = COLOUR[c["status"]] + mark + RESET
        lines.append("%s %s  %s" % (mark, c["label"].ljust(width), c["detail"]))
    s = report["summary"]
    lines.append("")
    lines.append("%d passed, %d warnings, %d failed, %d info" % (s[PASS], s[WARN], s[FAIL], s[INFO]))
    if s[FAIL]:
        lines.append("Needs work: fix the FAIL items first.")
    elif s[WARN]:
        lines.append("Nearly there: the WARN items are worth a look.")
    else:
        lines.append("Local SEO basics are in place.")
    return "\n".join(lines)


def build_parser():
    p = argparse.ArgumentParser(
        prog="local-seo-check",
        description="Check a local business website for local SEO basics: LocalBusiness schema, "
                    "name, address and phone, UK postcode, click-to-call, contact page, opening hours, "
                    "geo, map, sameAs and the town in the title.",
    )
    p.add_argument("--url", help="page to check, usually the home page, for example https://example.co.uk")
    p.add_argument("target", nargs="?", help=argparse.SUPPRESS)
    p.add_argument("--file", metavar="PATH", help="check a saved HTML file instead of fetching a URL")
    p.add_argument("--contact-url", metavar="URL",
                   help="contact page to check, instead of finding it from links and common paths")
    p.add_argument("--timeout", type=float, default=10.0, metavar="SECONDS",
                   help="timeout for each request (default 10)")
    p.add_argument("--json", action="store_true", help="print the report as JSON")
    p.add_argument("--version", action="version", version="local-seo-check %s" % __version__)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    url = args.url or args.target
    if bool(url) == bool(args.file):
        parser.print_usage(sys.stderr)
        print("local-seo-check: error: give either --url or --file", file=sys.stderr)
        return 2
    try:
        if args.file:
            try:
                with open(args.file, "rb") as fh:
                    html = fh.read().decode("utf-8", errors="replace")
            except OSError as e:
                print("local-seo-check: error: cannot read %s: %s" % (args.file, e.strerror or e), file=sys.stderr)
                return 2
            report = run(html=html, source=args.file, timeout=args.timeout, contact_url=args.contact_url)
        else:
            report = run(url, timeout=args.timeout, contact_url=args.contact_url)
    except ValueError as e:
        print("local-seo-check: error: %s" % e, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_text(report, colour=_use_colour(sys.stdout)))
    return 1 if report["summary"][FAIL] else 0
