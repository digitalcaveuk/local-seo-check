# Checks

This page explains exactly how each check decides. Everything is read from the HTML the server
sends for the page you give (and, for one check, the contact page). Nothing is looked up
anywhere else.

"Visible text" below means the page text with `<script>`, `<style>`, `<noscript>` and
`<template>` removed, and runs of spaces (including non-breaking spaces) collapsed.

## Which business is read

All `<script type="application/ld+json">` blocks are parsed. Nodes are collected from the top
level, from `@graph` arrays and from inside other nodes, and `{"@id": ...}` references are
followed to the full node when the page defines it (as Yoast, Rank Math and similar plugins do
for addresses).

The business is the `LocalBusiness` node (or a node of any schema.org subtype of
`LocalBusiness`) with the most of `name`, `address` and `telephone`. `@type` may be a string, a
list, or a full `https://schema.org/...` URL. If there is no such node, an `Organization` (or
`Corporation`, `OnlineBusiness`, `MedicalOrganization` and similar) that has an `address` is
used instead, with a warning.

If the business node has no `address` but has a `location` with an address, that address is
used.

## Page loads (`page`)

Only when checking a URL.

| Status | When |
| --- | --- |
| PASS | the page returns HTTP 2xx (redirects are followed and shown) |
| WARN | it loads but the HTML has fewer than 150 characters of visible text and no JSON-LD, or fewer than 300 characters in more than 30 KB of HTML. Either usually means the page is built by JavaScript |
| FAIL | a network error, HTTP 400 or above, or a known bot-protection page (Incapsula, Cloudflare challenge and similar) instead of the site. The report stops here |

## JSON-LD (`json_ld`)

| Status | When |
| --- | --- |
| PASS | every JSON-LD block parses as JSON. HTML comment and CDATA wrappers are removed first, and raw line breaks inside strings are allowed |
| WARN | there are no JSON-LD blocks |
| FAIL | any block is not valid JSON, for example a trailing comma. Search engines ignore an invalid block entirely |

## LocalBusiness schema (`local_business`)

| Status | When |
| --- | --- |
| PASS | a `LocalBusiness` node, or a subtype such as `Plumber`, `Dentist`, `Restaurant`, `HairSalon` or `Store`, is found |
| WARN | only an `Organization` style node with an address is found (it is read for the checks below), or `LocalBusiness` is only present as microdata, which this tool does not read |
| FAIL | none of the above. The detail lists the types that were found |

## Schema: name (`schema_name`)

PASS if the business has a `name`, FAIL if not. HTML entities such as `&amp;` are decoded.

## Schema: address (`schema_address`)

| Status | When |
| --- | --- |
| PASS | the address is a `PostalAddress` with `streetAddress`, `addressLocality`, `postalCode` and `addressCountry` |
| WARN | one or more of those four fields is missing, or the address is a plain text string |
| FAIL | there is no address, it is an object with every field empty, or it is an `@id` reference to a node the page does not define |

## Schema: telephone (`schema_telephone`)

PASS if `telephone` is set and has at least 7 digits. WARN if it is missing or shorter.

## UK postcode format (`postcode_format`)

The postcode is `postalCode`, or, for a plain text address, the first UK postcode found in it.

| Status | When |
| --- | --- |
| PASS | the postcode matches the Royal Mail format (outward code, optional space, inward code, with the letters that are never used in each position excluded). A missing space is allowed and noted |
| FAIL | `addressCountry` is the UK (`GB`, `UK`, `United Kingdom`, `England`, `Scotland`, `Wales`, `Northern Ireland` and similar) and the postcode does not match |
| INFO | skipped: no postcode, `addressCountry` is another country, or no country is set and the postcode is not a UK format |

The check is about format only. It does not look up whether a postcode exists.

## Schema: geo (`schema_geo`)

| Status | When |
| --- | --- |
| PASS | `geo` has numeric `latitude` and `longitude` in range. `latitude` and `longitude` set directly on the business also pass, with a note |
| WARN | missing, not numbers, out of range, or exactly 0,0 |

## Schema: opening hours (`schema_hours`)

PASS if there is an `openingHoursSpecification`, or `openingHours` as text such as
`Mo-Fr 09:00-17:00`. WARN if neither is present, or `openingHours` is not text.

## NAP on page (`nap_on_page`)

Looks for the schema postcode and phone number in the visible text.

- The postcode is matched case-insensitively, with or without the space, and not as part of a
  longer word (`LS1 4AP` matches `ls14ap` but not `LS1 4APX`).
- The phone is matched on its last 9 significant digits, allowing spaces, dots, dashes and
  brackets between digits, and not followed by another digit. `+44 113 496 0123` in the schema
  matches `(0113) 496-0123` and `+44 (0)113 496 0123` on the page.

| Status | When |
| --- | --- |
| PASS | every one of postcode and phone that the schema has is found |
| WARN | one or both are not in the visible text (they may only be in an image or added by JavaScript) |
| INFO | skipped: the schema has neither |

The detail also says whether the business name appears in the text. That does not change the
status, because names often appear only in a logo. If the phone is missing from the text but a
`tel:` link dials it (for example a link that just says "Phone"), the detail says so.

## Click-to-call link (`tel_link`)

Reads every `<a href="tel:...">` on the page. Phone numbers are compared on their last 9
significant digits after removing separators, a leading `+` or `00` and leading zeros, so
international and national forms of the same number match. Fewer than 7 digits never matches.

| Status | When |
| --- | --- |
| PASS | a `tel:` link matches the schema phone, or there are `tel:` links and no schema phone to compare with |
| WARN | there is no `tel:` link |
| FAIL | there are `tel:` links but none matches the schema phone, for example a theme placeholder such as `tel:0000000` |

## Contact page (`contact_page`)

The contact page is found in this order:

1. The page you give with `--contact-url`.
2. A contact link (as in step 4) to a section of the same page, such as `#contact`: the checked
   page itself is used.
3. If the checked page's own address has "contact" as a whole part (as in step 4), the page itself.
4. Up to three links on the checked page whose address has "contact" as a whole part
   (`/contact`, `/contacts`, `/contact-us/`, `/contact_us.html`, `/en/contactus`, but not
   `/contactors`), or whose link text says "contact", "get in touch" or "find us". Only links on
   the same site count.
5. Common paths: `/contact`, `/contact-us` (with and without a trailing slash), `/contact.html`,
   `/contact-us.html`, `/contact.php`, `/contactus`, `/get-in-touch`, `/find-us`. These are only
   tried if the site returns a real 404 for a random path, because some sites answer 200 for
   any address.

A candidate counts if it returns HTTP 2xx with HTML, stays on the same site, and is not a
redirect to the home page.

| Status | When |
| --- | --- |
| PASS | a contact page is found and shows the schema postcode and phone (matched as in "NAP on page") |
| WARN | no contact page is found (a linked contact page that does not load is named in the detail), or it does not show the postcode or phone |
| FAIL | the page given with `--contact-url` does not load |
| INFO | skipped: checking a saved file without `--contact-url` |

## Town in title or description (`town_in_title`)

Takes `addressLocality`, splits it on commas, and looks for each part as a whole word in the
`<title>` and the meta description. Case, full stops, apostrophes and hyphens are ignored, so
`St. Albans` matches `St Albans`, `King's Norton` matches `Kings Norton` and
`Stratford-upon-Avon` matches `Stratford upon Avon`.

| Status | When |
| --- | --- |
| PASS | found in the title, the description or both |
| WARN | found in neither |
| INFO | skipped: no `addressLocality` |

A business in a suburb whose title names the city will see a warning. Decide whether it applies.

## Map (`map`)

INFO only. Reports `hasMap` in the schema, map embeds (`<iframe>` with a map address) and map
links on the page. Recognised: Google Maps (`google.*/maps`, `maps.google.*`,
`maps.app.goo.gl`, `goo.gl/maps`, `g.page`), Bing Maps, Apple Maps and OpenStreetMap.

## sameAs profiles (`same_as`)

INFO only. How many non-empty `sameAs` links the business lists, and the sites they point to.

## Open Graph (`open_graph`)

INFO only. Which of `og:title`, `og:description`, `og:image`, `og:url` and `og:type` are set.

## Language and hreflang (`hreflang`)

INFO only. The `<html lang>` value, every `hreflang` code from `<link rel="alternate">`,
whether `x-default` is present, and any code that is not a valid language (and optional script
and region) code, such as `en_GB` with an underscore. No hreflang at all is normal for a
one-language site.
