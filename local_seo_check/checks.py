"""Local SEO checks for one page of a local business website. Standard library only."""

import datetime
import re
import urllib.parse
import uuid

from . import __version__
from .net import fetch
from .parse import (
    LOCAL_BUSINESS_TYPES, ORGANIZATION_TYPES, Graph, as_text, first, load_jsonld,
    parse_html, type_names,
)

PASS, WARN, FAIL, INFO = "pass", "warn", "fail", "info"

UK_COUNTRIES = {"gb", "gbr", "uk", "united kingdom", "great britain", "england", "scotland",
                "wales", "northern ireland"}

# Royal Mail format rules: outward code (area + district) and inward code (sector + unit).
# Letters never used in certain positions are excluded, so "B1 1AA" passes and "BI 1AA" does not.
UK_POSTCODE = re.compile(
    r"^(?:GIR ?0AA|[A-PR-UWYZ](?:[0-9]{1,2}|[A-HK-Y][0-9]{1,2}|[0-9][A-HJKPSTUW]"
    r"|[A-HK-Y][0-9][ABEHMNPRVWXY]) ?[0-9][ABD-HJLNP-UW-Z]{2})$"
)

UK_POSTCODE_IN_TEXT = re.compile(r"(?<![A-Z0-9])" + UK_POSTCODE.pattern[1:-1] + r"(?![A-Z0-9])")

CONTACT_PATHS = ("/contact", "/contact-us", "/contact/", "/contact-us/", "/contact.html",
                 "/contact-us.html", "/contact.php", "/contactus", "/get-in-touch", "/find-us")
# "contact" as a whole path part: /contact, /contacts, /contact-us/, /contact_us.html, /en/contactus. Not /contactors.
CONTACT_PATH = re.compile(r"(?:^|[/_.-])contact(?:s|[-_]?us)?(?:[/_.-]|$)")
CONTACT_TEXT = re.compile(r"\bcontact\b|\bget in touch\b|\bfind us\b", re.I)

OG_CORE = ("og:title", "og:description", "og:image", "og:url", "og:type")
HREFLANG_CODE = re.compile(r"^(?:x-default|[a-z]{2,3}(?:-[a-z]{4})?(?:-(?:[a-z]{2}|\d{3}))?)$", re.I)


def result(cid, label, status, detail, **extra):
    d = {"id": cid, "label": label, "status": status, "detail": detail}
    d.update(extra)
    return d


def skipped(cid, label, why="no LocalBusiness schema to read"):
    return result(cid, label, INFO, "skipped: %s" % why)


# --------------------------------------------------------------------------
# Normalising phone numbers and postcodes
# --------------------------------------------------------------------------

def phone_core(number):
    """Significant digits of a phone number: no separators, no 00 or + prefix, no leading 0.

    "+44 (0)113 496 0123", "0113 496 0123" and "tel:+441134960123" all end in "134960123".
    """
    d = re.sub(r"\D", "", number or "")
    return d.lstrip("0")


def same_phone(a, b):
    """True when two numbers agree on their last 9 significant digits (or all, if shorter).

    Fewer than 7 digits is never treated as a match. Comparing the tail means the
    international (+44 113...) and national (0113...) forms of one number match.
    """
    da, db = phone_core(a), phone_core(b)
    n = min(9, len(da), len(db))
    return n >= 7 and da[-n:] == db[-n:]


def phone_in_text(number, text):
    """Find a phone number in page text, allowing spaces, dots, dashes and brackets between digits."""
    core = phone_core(number)[-9:]
    if len(core) < 7:
        return False
    sep = r"[\s().\-]{0,3}"
    pattern = sep.join(core) + r"(?![\s.\-]?\d)"
    return re.search(pattern, text) is not None


def normalise_postcode(pc):
    return re.sub(r"\s+", "", pc or "").upper()


def is_uk_postcode(pc):
    s = " ".join((pc or "").upper().split())
    return bool(UK_POSTCODE.match(s))


def postcode_in_text(pc, text):
    """Find a postcode in page text, case-insensitive, with or without the space."""
    pc = (pc or "").strip()
    if not pc:
        return False
    compact = normalise_postcode(pc)
    if is_uk_postcode(pc) and len(compact) >= 5:
        body = re.escape(compact[:-3]) + r"\s*" + re.escape(compact[-3:])
    else:
        body = r"\s*".join(re.escape(tok) for tok in pc.split())
    return re.search(r"(?<![A-Za-z0-9])" + body + r"(?![A-Za-z0-9])", text, re.I) is not None


def is_uk_country(country):
    return (country or "").strip().lower().rstrip(".") in UK_COUNTRIES


# --------------------------------------------------------------------------
# The business described by the page's JSON-LD
# --------------------------------------------------------------------------

class Business:
    """The fields the checks need, read from one LocalBusiness (or Organization) node."""

    def __init__(self, graph, node, kind):
        self.node = node
        self.kind = kind              # "local" or "organization"
        self.types = type_names(node)
        self.name = as_text(node.get("name"))
        addr = graph.resolve(first(node.get("address")))
        if addr is None:
            loc = graph.resolve(first(node.get("location")))
            if isinstance(loc, dict):
                addr = graph.resolve(first(loc.get("address")))
        self.address_raw = addr
        self.address = {}
        self.address_text = ""
        if isinstance(addr, dict):
            for key in ("streetAddress", "addressLocality", "addressRegion", "postalCode",
                        "addressCountry"):
                self.address[key] = as_text(addr.get(key))
        elif isinstance(addr, str):
            self.address_text = as_text(addr)
        self.telephone = as_text(node.get("telephone"))
        geo = graph.resolve(first(node.get("geo")))
        self.geo = geo if isinstance(geo, dict) else None
        self.hours_spec = node.get("openingHoursSpecification")
        self.hours = node.get("openingHours")
        same = node.get("sameAs") or []
        if isinstance(same, str):
            same = [same]
        self.same_as = [s.strip() for s in same if isinstance(s, str) and s.strip()]
        self.has_map = as_text(node.get("hasMap"))

    @property
    def postcode(self):
        """postalCode, or a UK postcode found inside a plain text address."""
        if self.address.get("postalCode"):
            return self.address["postalCode"]
        m = UK_POSTCODE_IN_TEXT.search(self.address_text.upper()) if self.address_text else None
        return m.group(0) if m else ""

    @property
    def locality(self):
        return self.address.get("addressLocality", "")

    @property
    def country(self):
        return self.address.get("addressCountry", "")

    @property
    def label(self):
        t = "/".join(self.types) or "?"
        return "%s \"%s\"" % (t, self.name) if self.name else t


def _completeness(graph, node):
    b = Business(graph, node, "local")
    return sum(bool(x) for x in (b.name, b.address or b.address_text, b.telephone))


def find_business(graph):
    """Pick the LocalBusiness node with the most of name, address and telephone.

    Falls back to an Organization node with an address. Returns (Business or None, count).
    """
    local = graph.of_types(LOCAL_BUSINESS_TYPES)
    if local:
        best = max(local, key=lambda n: _completeness(graph, n))
        return Business(graph, best, "local"), len(local)
    orgs = [n for n in graph.of_types(ORGANIZATION_TYPES)
            if graph.resolve(first(n.get("address"))) is not None]
    if orgs:
        best = max(orgs, key=lambda n: _completeness(graph, n))
        return Business(graph, best, "organization"), len(orgs)
    return None, 0


# --------------------------------------------------------------------------
# Checks. Each returns a dict: id, label, status, detail (plus optional extras).
# --------------------------------------------------------------------------

def check_json_ld(raw_blocks, errors):
    label = "JSON-LD"
    if not raw_blocks:
        return result("json_ld", label, WARN, "no <script type=\"application/ld+json\"> blocks found", blocks=0)
    if errors:
        bad = "; ".join("block %d: %s" % e for e in errors[:3])
        return result("json_ld", label, FAIL,
                      "%d of %d blocks are not valid JSON, search engines ignore them (%s)"
                      % (len(errors), len(raw_blocks), bad), blocks=len(raw_blocks), invalid=len(errors))
    return result("json_ld", label, PASS, "%d block(s), all valid JSON" % len(raw_blocks),
                  blocks=len(raw_blocks), invalid=0)


def check_local_business(biz, count, microdata_types, graph=None):
    label = "LocalBusiness schema"
    if biz is None:
        micro = [t for t in microdata_types
                 if re.sub(r"^https?://(www\.)?schema\.org/", "", t, flags=re.I) in LOCAL_BUSINESS_TYPES]
        if micro:
            return result("local_business", label, WARN,
                          "only found as microdata (%s); this tool reads JSON-LD, the format Google recommends"
                          % micro[0])
        seen = []
        for n in (graph.nodes if graph else []):
            for t in type_names(n):
                if t not in seen:
                    seen.append(t)
        found = "; types found: %s" % ", ".join(seen[:6]) if seen else ""
        return result("local_business", label, FAIL,
                      "no LocalBusiness (or subtype such as Plumber, Dentist, Restaurant) in JSON-LD%s" % found)
    more = " (%d found, using the most complete)" % count if count > 1 else ""
    if biz.kind == "organization":
        return result("local_business", label, WARN,
                      "found %s but no LocalBusiness type; use LocalBusiness or a subtype for a local "
                      "business. Reading its details for the checks below%s" % (biz.label, more),
                      type=biz.types)
    return result("local_business", label, PASS, "%s%s" % (biz.label, more), type=biz.types)


def check_schema_name(biz):
    label = "Schema: name"
    if biz is None:
        return skipped("schema_name", label)
    if not biz.name:
        return result("schema_name", label, FAIL, "no name in the business schema")
    return result("schema_name", label, PASS, biz.name, value=biz.name)


def check_schema_address(biz):
    label = "Schema: address"
    if biz is None:
        return skipped("schema_address", label)
    if biz.address_text:
        return result("schema_address", label, WARN,
                      "address is plain text (%s); use a PostalAddress with separate fields" % biz.address_text,
                      value=biz.address_text)
    if not biz.address and biz.address_raw is None:
        return result("schema_address", label, FAIL, "no address in the business schema")
    raw = biz.address_raw
    if isinstance(raw, dict) and set(raw) == {"@id"}:
        return result("schema_address", label, FAIL,
                      "address points to @id %s, which is not defined on the page" % raw["@id"])
    if not any(biz.address.values()):
        return result("schema_address", label, FAIL, "address is present but every field is empty")
    missing = [k for k in ("streetAddress", "addressLocality", "postalCode", "addressCountry")
               if not biz.address.get(k)]
    shown = ", ".join(v for v in (biz.address.get(k) for k in
                      ("streetAddress", "addressLocality", "addressRegion", "postalCode", "addressCountry")) if v)
    if missing:
        return result("schema_address", label, WARN, "missing %s (%s)" % (", ".join(missing), shown or "empty"),
                      value=biz.address, missing=missing)
    return result("schema_address", label, PASS, shown, value=biz.address)


def check_schema_telephone(biz):
    label = "Schema: telephone"
    if biz is None:
        return skipped("schema_telephone", label)
    if not biz.telephone:
        return result("schema_telephone", label, WARN, "no telephone in the business schema")
    if len(phone_core(biz.telephone)) < 7:
        return result("schema_telephone", label, WARN, "does not look like a full phone number: %s" % biz.telephone,
                      value=biz.telephone)
    return result("schema_telephone", label, PASS, biz.telephone, value=biz.telephone)


def check_postcode(biz):
    label = "UK postcode format"
    if biz is None:
        return skipped("postcode_format", label)
    pc = biz.postcode
    if not pc:
        return skipped("postcode_format", label, "no postalCode in the schema address")
    country = biz.country
    if country and not is_uk_country(country):
        return skipped("postcode_format", label, "address country is %s" % country)
    if is_uk_postcode(pc):
        if " " not in pc.strip():
            return result("postcode_format", label, PASS,
                          "%s is valid (usually written with a space: %s %s)"
                          % (pc, normalise_postcode(pc)[:-3], normalise_postcode(pc)[-3:]), value=pc)
        note = "" if country else " (add addressCountry \"GB\" to make the country explicit)"
        return result("postcode_format", label, PASS, "%s is a valid UK postcode%s" % (pc, note), value=pc)
    if country:
        return result("postcode_format", label, FAIL,
                      "%s is not a valid UK postcode format" % pc, value=pc)
    return skipped("postcode_format", label, "%s is not a UK postcode and no addressCountry is set" % pc)


def check_geo(biz):
    label = "Schema: geo"
    if biz is None:
        return skipped("schema_geo", label)
    source, note = biz.geo, ""
    if not source and ("latitude" in biz.node or "longitude" in biz.node):
        source, note = biz.node, " (set directly on the business; Google's examples use geo)"
    if not source:
        return result("schema_geo", label, WARN, "no geo coordinates (latitude and longitude)")
    try:
        lat = float(as_text(source.get("latitude")))
        lon = float(as_text(source.get("longitude")))
    except ValueError:
        return result("schema_geo", label, WARN, "geo is present but latitude or longitude is not a number")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return result("schema_geo", label, WARN, "geo looks wrong: %s, %s" % (lat, lon))
    return result("schema_geo", label, PASS, "%s, %s%s" % (lat, lon, note), value=[lat, lon])


def check_hours(biz):
    label = "Schema: opening hours"
    if biz is None:
        return skipped("schema_hours", label)
    if biz.hours_spec:
        n = len(biz.hours_spec) if isinstance(biz.hours_spec, list) else 1
        return result("schema_hours", label, PASS, "openingHoursSpecification with %d entr%s"
                      % (n, "y" if n == 1 else "ies"))
    if biz.hours:
        hours = biz.hours if isinstance(biz.hours, list) else [biz.hours]
        values = [h.strip() for h in hours if isinstance(h, str) and h.strip()]
        if not values:
            return result("schema_hours", label, WARN,
                          "openingHours is set but is not text such as \"Mo-Fr 09:00-17:00\"")
        return result("schema_hours", label, PASS, "openingHours: %s" % ", ".join(values))
    return result("schema_hours", label, WARN, "no openingHoursSpecification or openingHours")


def check_nap_on_page(biz, text, tel_links=()):
    label = "NAP on page"
    if biz is None:
        return skipped("nap_on_page", label)
    found, missing = [], []
    if biz.postcode:
        (found if postcode_in_text(biz.postcode, text) else missing).append("postcode %s" % biz.postcode)
    if biz.telephone and len(phone_core(biz.telephone)) >= 7:
        (found if phone_in_text(biz.telephone, text) else missing).append("phone %s" % biz.telephone)
    if not found and not missing:
        return skipped("nap_on_page", label, "the schema has no postcode or telephone to look for")
    name_note = ""
    if biz.name:
        in_text = biz.name.lower() in text.lower()
        name_note = "; name %s" % ("found" if in_text else "not found in text (it may only be in the logo)")
    if missing and biz.telephone and any(m.startswith("phone") for m in missing) and any(
            same_phone(tel_number(h), biz.telephone) for h in tel_links):
        name_note += "; the phone is in a tel: link, but the link text does not show the number"
    if missing:
        return result("nap_on_page", label, WARN,
                      "schema %s not in the visible page text%s" % (" and ".join(missing), name_note),
                      found=found, missing=missing)
    return result("nap_on_page", label, PASS, "%s found in the visible text%s" % (" and ".join(found), name_note),
                  found=found, missing=[])


def tel_number(href):
    return urllib.parse.unquote(href[4:]).split(";")[0].strip()


def check_tel_link(biz, tel_links):
    label = "Click-to-call link"
    numbers = []
    for h in tel_links:
        n = tel_number(h)
        if n and n not in numbers:
            numbers.append(n)
    if not numbers:
        return result("tel_link", label, WARN, "no tel: link, so phone visitors cannot tap to call")
    if biz is None or not biz.telephone or len(phone_core(biz.telephone)) < 7:
        return result("tel_link", label, PASS, "%d tel: number(s): %s (no schema phone to compare)"
                      % (len(numbers), ", ".join(numbers[:3])), numbers=numbers)
    if any(same_phone(n, biz.telephone) for n in numbers):
        return result("tel_link", label, PASS, "tel: link matches the schema phone %s" % biz.telephone,
                      numbers=numbers)
    return result("tel_link", label, FAIL, "tel: link(s) %s do not match the schema phone %s"
                  % (", ".join(numbers[:3]), biz.telephone), numbers=numbers)


def _fold(s):
    """Lower case, dots and apostrophes dropped, hyphens made spaces: "St. Albans" == "st albans"."""
    s = s.lower().replace(".", "").replace("'", "").replace("\u2019", "").replace("-", " ")
    return " ".join(s.split())


def check_town_in_title(biz, page):
    label = "Town in title or description"
    if biz is None:
        return skipped("town_in_title", label)
    loc = biz.locality
    if not loc:
        return skipped("town_in_title", label, "no addressLocality in the schema address")
    towns = [t.strip() for t in loc.split(",") if len(t.strip()) >= 2]
    fields = (("title", page.title or ""), ("meta description", page.meta.get("description", "")))
    for t in towns:
        pat = r"(?<![a-z0-9])" + re.escape(_fold(t)) + r"(?![a-z0-9])"
        where = [name for name, value in fields if re.search(pat, _fold(value))]
        if where:
            return result("town_in_title", label, PASS, "\"%s\" appears in the %s" % (t, " and ".join(where)),
                          value=t)
    return result("town_in_title", label, WARN,
                  "\"%s\" (addressLocality) is not in the title or meta description" % loc, value=loc)


def check_map(biz, page):
    label = "Map"
    found = []
    if biz is not None and biz.has_map:
        found.append("hasMap in schema")
    links = page.map_links()
    embeds = [s for s in page.iframes if s in links]
    if embeds:
        found.append("%d map embed(s)" % len(embeds))
    other = [h for h in links if h not in embeds]
    if other:
        found.append("%d map link(s)" % len(set(other)))
    if not found:
        return result("map", label, INFO, "no map embed, map link or hasMap found")
    return result("map", label, INFO, ", ".join(found))


def check_same_as(biz):
    label = "sameAs profiles"
    if biz is None:
        return skipped("same_as", label)
    if not biz.same_as:
        return result("same_as", label, INFO, "none listed (links to your social and directory profiles)", count=0)
    hosts = []
    for u in biz.same_as:
        h = (urllib.parse.urlsplit(u).hostname or u).lower()
        h = h[4:] if h.startswith("www.") else h
        if h not in hosts:
            hosts.append(h)
    return result("same_as", label, INFO, "%d: %s" % (len(biz.same_as), ", ".join(hosts[:8])),
                  count=len(biz.same_as), value=biz.same_as)


def check_open_graph(page):
    label = "Open Graph"
    have = [t for t in OG_CORE if page.meta.get(t)]
    missing = [t for t in OG_CORE if t not in have]
    if not have:
        return result("open_graph", label, INFO, "no og: tags (link previews on social sites will be guessed)")
    if missing:
        return result("open_graph", label, INFO, "%d of %d core tags, missing %s"
                      % (len(have), len(OG_CORE), ", ".join(missing)), missing=missing)
    return result("open_graph", label, INFO, "all %d core tags present" % len(OG_CORE), missing=[])


def check_hreflang(page):
    label = "Language and hreflang"
    lang = "html lang=%s" % page.lang if page.lang else "no html lang attribute"
    if not page.hreflang:
        return result("hreflang", label, INFO, "%s; no hreflang links (fine for a one-language site)" % lang)
    codes = []
    for code, _ in page.hreflang:
        if code not in codes:
            codes.append(code)
    bad = [c for c in codes if not HREFLANG_CODE.match(c)]
    detail = "%s; %d hreflang link(s): %s" % (lang, len(page.hreflang), ", ".join(codes[:6]))
    if "x-default" not in [c.lower() for c in codes]:
        detail += "; no x-default"
    if bad:
        detail += "; not valid codes: %s" % ", ".join(bad)
    return result("hreflang", label, INFO, detail, value=codes)


# --------------------------------------------------------------------------
# Contact page
# --------------------------------------------------------------------------

def _host(url):
    h = (urllib.parse.urlsplit(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def _strip_fragment(url):
    return urllib.parse.urldefrag(url)[0]


def contact_candidates(page, base_url):
    """Links on the page that look like a contact page, same site only, in page order."""
    out = []
    host = _host(base_url)
    for href, text in page.links:
        if not href or href.lower().startswith(("mailto:", "tel:", "javascript:", "sms:", "data:")):
            continue
        url = urllib.parse.urljoin(base_url, href)
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or _host(url) != host:
            continue
        if CONTACT_PATH.search(parts.path.lower()) or "contact" in parts.fragment.lower() or CONTACT_TEXT.search(text):
            if url not in out:
                out.append(url)
    return out


def _content_check(biz, text, where):
    if biz is None:
        return PASS, "%s (no schema to compare the address and phone with)" % where
    missing = []
    if biz.postcode and not postcode_in_text(biz.postcode, text):
        missing.append("postcode")
    if biz.telephone and len(phone_core(biz.telephone)) >= 7 and not phone_in_text(biz.telephone, text):
        missing.append("phone")
    if missing:
        return WARN, "%s, but it does not show the schema %s" % (where, " or ".join(missing))
    shown = [x for x, v in (("postcode", biz.postcode), ("phone", biz.telephone)) if v]
    return PASS, "%s, shows the %s" % (where, " and ".join(shown) if shown else "page")


def check_contact_page(biz, page, page_url, page_text, timeout, contact_url=None):
    label = "Contact page"

    def load(url):
        r = fetch(url, timeout=timeout)
        if not r.ok or not r.is_html or _host(r.final_url) != _host(page_url):
            return None
        final_path = urllib.parse.urlsplit(r.final_url).path or "/"
        if final_path == "/" and (urllib.parse.urlsplit(url).path or "/") != "/":
            return None  # redirected to the home page
        return r

    if contact_url:
        r = load(contact_url)
        if r is None:
            return result("contact_page", label, FAIL, "%s did not load as an HTML page" % contact_url)
        status, detail = _content_check(biz, parse_html(r.text).text, "found at %s" % r.final_url)
        return result("contact_page", label, status, detail, value=r.final_url)

    page_nofrag = _strip_fragment(page_url)
    candidates = contact_candidates(page, page_url)
    for url in candidates:
        if _strip_fragment(url) == page_nofrag:
            status, detail = _content_check(biz, page_text, "contact section on this page (%s)" % url)
            return result("contact_page", label, status, detail, value=url)
    if CONTACT_PATH.search(urllib.parse.urlsplit(page_url).path.lower()):
        status, detail = _content_check(biz, page_text, "this page is the contact page")
        return result("contact_page", label, status, detail, value=page_url)
    broken = []
    for url in candidates[:3]:
        r = load(_strip_fragment(url))
        if r is not None:
            status, detail = _content_check(biz, parse_html(r.text).text, "linked from this page: %s" % r.final_url)
            return result("contact_page", label, status, detail, value=r.final_url)
        broken.append(_strip_fragment(url))
    lead = ("the contact link on this page (%s) did not load" % broken[0] if broken
            else "no contact link on this page")

    # Nothing linked. Guess common paths, but only if the site returns a real 404 for nonsense.
    origin = "%s://%s" % urllib.parse.urlsplit(page_url)[:2]
    probe = fetch(origin + "/local-seo-check-%s" % uuid.uuid4().hex[:12], timeout=timeout)
    if probe.ok:
        return result("contact_page", label, WARN,
                      "%s, and the site answers 200 for any path so common paths cannot be tested "
                      "(use --contact-url)" % lead)
    for path in CONTACT_PATHS:
        r = load(origin + path)
        if r is not None:
            status, detail = _content_check(biz, parse_html(r.text).text, "found at %s (%s)"
                                            % (r.final_url, "not linked from this page" if not broken
                                               else "the linked %s did not load" % broken[0]))
            return result("contact_page", label, status, detail, value=r.final_url)
    return result("contact_page", label, WARN,
                  "%s and none at %s" % (lead, ", ".join(CONTACT_PATHS[:2] + ("...",))))


# --------------------------------------------------------------------------
# Runner
# --------------------------------------------------------------------------

CHALLENGE_SIGNS = ("_Incapsula_Resource", "cf-chl-", "challenge-platform", "Just a moment...",
                   "Attention Required! | Cloudflare", "sgcaptcha", "DDoS protection by")


def looks_blocked(html, page):
    """Is the fetched page a bot check (blocked=True) or a near-empty JavaScript shell?

    Returns (blocked, reason); reason is "" when the page looks normal.
    """
    head = html[:20000]
    for sign in CHALLENGE_SIGNS:
        if sign in head and len(page.text) < 2000:
            return True, "the server sent a bot-protection page instead (%s)" % sign
    if (len(page.text) < 150 and not page.jsonld_raw) or (len(page.text) < 300 and len(html) > 30000):
        return False, "the HTML has almost no text (%d characters; is it built by JavaScript?)" % len(page.text)
    return False, ""


def normalise_url(url):
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("not a valid URL: %s" % url)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path or "/", parts.query, ""))


def run(url=None, timeout=10.0, contact_url=None, html=None, source=None):
    """Check one page. Pass url to fetch it, or html (and a source label) to check saved HTML.

    Returns a report dict with checks and a summary count.
    """
    started = datetime.datetime.now(datetime.timezone.utc)
    if contact_url:
        contact_url = normalise_url(contact_url)
    if html is None:
        url = normalise_url(url)
    report = {
        "tool": "local-seo-check",
        "version": __version__,
        "url": url or source,
        "final_url": url or source,
        "checked_at": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "checks": [],
    }
    checks = report["checks"]
    if html is None:
        r = fetch(url, timeout=timeout)
        report["final_url"] = r.final_url
        if not r.ok:
            checks.append(result("page", "Page loads", FAIL, r.error or "HTTP %s" % r.status, value=r.status))
            report["summary"] = summarise(checks)
            return report
        moved = "" if r.final_url == url else " (after redirect to %s)" % r.final_url
        html = r.text
        page = parse_html(html)
        blocked, why = looks_blocked(html, page)
        if blocked:
            checks.append(result("page", "Page loads", FAIL, "HTTP %s%s, but %s. Save the page from a browser "
                                 "and check it with --file" % (r.status, moved, why), value=r.status))
            report["summary"] = summarise(checks)
            return report
        if why:
            checks.append(result("page", "Page loads", WARN, "HTTP %s%s, but %s, so the results below may not "
                                 "match what visitors see" % (r.status, moved, why), value=r.status))
        else:
            checks.append(result("page", "Page loads", PASS, "HTTP %s%s" % (r.status, moved), value=r.status))
    page = parse_html(html)
    text = page.text
    parsed, errors = load_jsonld(page.jsonld_raw)
    graph = Graph(parsed)
    biz, count = find_business(graph)

    checks.append(check_json_ld(page.jsonld_raw, errors))
    checks.append(check_local_business(biz, count, page.microdata_types, graph))
    checks.append(check_schema_name(biz))
    checks.append(check_schema_address(biz))
    checks.append(check_schema_telephone(biz))
    checks.append(check_postcode(biz))
    checks.append(check_geo(biz))
    checks.append(check_hours(biz))
    checks.append(check_nap_on_page(biz, text, page.tel_links))
    checks.append(check_tel_link(biz, page.tel_links))
    if url:
        checks.append(check_contact_page(biz, page, report["final_url"], text, timeout, contact_url=contact_url))
    elif contact_url:
        checks.append(check_contact_page(biz, page, contact_url, text, timeout, contact_url=contact_url))
    else:
        checks.append(skipped("contact_page", "Contact page", "checking saved HTML (use --contact-url)"))
    checks.append(check_town_in_title(biz, page))
    checks.append(check_map(biz, page))
    checks.append(check_same_as(biz))
    checks.append(check_open_graph(page))
    checks.append(check_hreflang(page))
    report["summary"] = summarise(checks)
    return report


def summarise(checks):
    counts = {PASS: 0, WARN: 0, FAIL: 0, INFO: 0}
    for c in checks:
        counts[c["status"]] += 1
    return counts
