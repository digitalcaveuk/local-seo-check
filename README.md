# local-seo-check

A small command line tool that checks one page of a local business website for the local SEO
basics and prints a clear report. It reads the page's own HTML and JSON-LD and answers the
questions that matter for a local business: is there `LocalBusiness` schema, does it carry a
name, address and phone number, do those match what visitors see on the page, does the
click-to-call link dial the same number, is the postcode valid, and can people find a contact
page.

No dependencies beyond the Python standard library. Runs anywhere Python 3.8+ runs, or as a
Docker image. It never calls Google or any other API: everything it reports can be checked by
viewing the page source yourself.

## What it checks

| Check | ID | PASS | WARN | FAIL |
| --- | --- | --- | --- | --- |
| Page loads | `page` | HTTP 2xx after redirects | the HTML has almost no text (built by JavaScript?) | an error, HTTP 400 or above, or a bot-protection page instead of the site |
| JSON-LD | `json_ld` | every `application/ld+json` block is valid JSON | no JSON-LD blocks | any block is not valid JSON |
| LocalBusiness schema | `local_business` | a `LocalBusiness` node, or any of its schema.org subtypes (`Plumber`, `Dentist`, `Restaurant`...) | only an `Organization` with an address, or only microdata | none found |
| Schema: name | `schema_name` | `name` is set | | `name` missing |
| Schema: address | `schema_address` | a `PostalAddress` with `streetAddress`, `addressLocality`, `postalCode` and `addressCountry` | some of those fields missing, or the address is plain text | no address, every field empty, or an `@id` reference the page does not define |
| Schema: telephone | `schema_telephone` | `telephone` has at least 7 digits | missing or too short | |
| UK postcode format | `postcode_format` | `postalCode` matches the Royal Mail format | | `addressCountry` is the UK and the postcode is not a valid format |
| Schema: geo | `schema_geo` | latitude and longitude are numbers in range | missing, not numbers, or 0,0 | |
| Schema: opening hours | `schema_hours` | `openingHoursSpecification` or text `openingHours` | missing, or not text | |
| NAP on page | `nap_on_page` | the schema postcode and phone both appear in the visible page text | either one is missing from the text | |
| Click-to-call link | `tel_link` | a `tel:` link that matches the schema phone (or any `tel:` link if there is no schema phone) | no `tel:` link | `tel:` links exist but none matches the schema phone |
| Contact page | `contact_page` | a contact page is found and shows the schema postcode and phone | not found, or it does not show them | the page given with `--contact-url` does not load |
| Town in title or description | `town_in_title` | the schema `addressLocality` appears in the `<title>` or meta description | it appears in neither | |
| Map | `map` | INFO only: Google, Apple, Bing or OpenStreetMap embeds and links, and `hasMap` | | |
| sameAs profiles | `same_as` | INFO only: how many `sameAs` links the schema lists, and their sites | | |
| Open Graph | `open_graph` | INFO only: which of `og:title`, `og:description`, `og:image`, `og:url`, `og:type` are set | | |
| Language and hreflang | `hreflang` | INFO only: `<html lang>`, hreflang codes, `x-default`, codes that are not valid | | |

Checks that need schema data report `INFO ... skipped` when there is none, so one missing
block does not produce a wall of failures. The [full documentation](https://local-seo-check.readthedocs.io)
explains exactly how each check decides.

Each line is marked `PASS`, `WARN`, `FAIL` or `INFO`. The exit code is `1` if anything failed,
`0` otherwise, so it drops straight into a CI pipeline or a deploy script.

## Install

```sh
pip install git+https://github.com/digitalcaveuk/local-seo-check
```

Or run it without installing, from a clone:

```sh
git clone https://github.com/digitalcaveuk/local-seo-check
cd local-seo-check
python3 -m local_seo_check --url https://example.co.uk
```

Or with Docker:

```sh
docker build -t local-seo-check .
docker run --rm local-seo-check --url https://example.co.uk
```

## Usage

```
local-seo-check --url https://example.co.uk [--contact-url URL] [--timeout 10] [--json]
local-seo-check --file page.html [--contact-url URL] [--json]
```

| Option | Meaning |
| --- | --- |
| `--url URL` | the page to check, usually the home page or a location page (`example.co.uk` works too, https is assumed) |
| `--file PATH` | check a saved HTML file instead, for example a build output or a page saved from a browser |
| `--contact-url URL` | the contact page to check, instead of finding it from links and common paths |
| `--timeout S` | seconds to wait for each request (default 10) |
| `--json` | print the full report as JSON instead of text |
| `--version` | print the version |

## Example output

```
$ local-seo-check --url https://problem-plumbing.example/
local-seo-check 0.1.0  https://problem-plumbing.example/
checked at 2026-11-27T15:41:41Z

[PASS] Page loads                    HTTP 200
[FAIL] JSON-LD                       1 of 2 blocks are not valid JSON, search engines ignore them (block 2: Illegal trailing comma before end of object: line 1 column 82 (char 81))
[WARN] LocalBusiness schema          found Organization "Problem Plumbing" but no LocalBusiness type; use LocalBusiness or a subtype for a local business. Reading its details for the checks below
[PASS] Schema: name                  Problem Plumbing
[PASS] Schema: address               2 Example Road, St. Albans, LS1 4CP, United Kingdom
[PASS] Schema: telephone             0113 496 0555
[FAIL] UK postcode format            LS1 4CP is not a valid UK postcode format
[WARN] Schema: geo                   no geo coordinates (latitude and longitude)
[WARN] Schema: opening hours         no openingHoursSpecification or openingHours
[WARN] NAP on page                   schema postcode LS1 4CP and phone 0113 496 0555 not in the visible page text; name found
[FAIL] Click-to-call link            tel: link(s) 01134960777 do not match the schema phone 0113 496 0555
[WARN] Contact page                  found at https://problem-plumbing.example/contact (not linked from this page), but it does not show the schema postcode or phone
[WARN] Town in title or description  "St. Albans" (addressLocality) is not in the title or meta description
[INFO] Map                           no map embed, map link or hasMap found
[INFO] sameAs profiles               none listed (links to your social and directory profiles)
[INFO] Open Graph                    no og: tags (link previews on social sites will be guessed)
[INFO] Language and hreflang         no html lang attribute; 1 hreflang link(s): en_GB; no x-default; not valid codes: en_GB

4 passed, 6 warnings, 3 failed, 4 info
Needs work: fix the FAIL items first.
```

This is the `problems.html` test fixture served locally. With `--json` every check has an `id`,
`label`, `status` (`pass`, `warn`, `fail`, `info`) and `detail`, some have extra fields such as
`value`, and there is a `summary` count:

```json
{
  "tool": "local-seo-check",
  "url": "https://problem-plumbing.example/",
  "checks": [
    {"id": "tel_link", "label": "Click-to-call link", "status": "fail",
     "detail": "tel: link(s) 01134960777 do not match the schema phone 0113 496 0555",
     "numbers": ["01134960777"]}
  ],
  "summary": {"pass": 4, "warn": 6, "fail": 3, "info": 4}
}
```

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | no check failed (warnings and info lines are allowed) |
| `1` | at least one check failed |
| `2` | usage error: no URL or file, both given, an invalid URL, or a file that cannot be read |
| `130` | interrupted with Ctrl+C |

## Using it in CI

A GitHub Actions job that checks the live home page and a location page after each deploy:

```yaml
name: local-seo
on:
  workflow_dispatch:
  push:
    branches: [main]
jobs:
  local-seo:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install git+https://github.com/digitalcaveuk/local-seo-check
      - run: local-seo-check --url https://example.co.uk
      - run: local-seo-check --url https://example.co.uk/leeds/ --contact-url https://example.co.uk/contact/
```

Static site? Check the built HTML before it is deployed:

```yaml
      - run: local-seo-check --file public/index.html
```

## Why it exists

Local search leans on a business's details being clear and consistent: the same name,
address and phone number in the structured data, on the page and in the click-to-call link.
On small business sites those details drift. A phone number changes in the footer but not in
the schema, a theme ships a placeholder `tel:` link, a plugin writes an empty `PostalAddress`,
or the schema is there but one stray comma means search engines ignore all of it. None of this
is visible when you look at the page in a browser.

local-seo-check is the quick look we wanted to run on every local business site. It is
deliberately small: one page, one command, a readable report, a sensible exit code. It is not
a rank tracker and does not look at Google Business Profile, reviews or citations.

## How the matching works

- **Phone numbers** are compared on their last 9 significant digits, after dropping spaces,
  brackets, dashes, a leading `+` or `00` and leading zeros. So `+44 (0)113 496 0123`,
  `0113 496 0123` and `tel:+441134960123` all match. Fewer than 7 digits never matches.
- **Postcodes** are matched case-insensitively, with or without the space (`LS1 4AP`, `ls14ap`).
- **Visible text** is the page text with `<script>`, `<style>`, `<noscript>` and `<template>`
  removed. A number that only exists in a script or an image does not count.
- **The town** is `addressLocality`, split on commas, compared without case, full stops,
  apostrophes or hyphens, so `St. Albans` matches `St Albans`.

## Limits

- It checks one page per run (plus the contact page). Run it once per location page.
- It reads the HTML the server sends. Content added later by JavaScript is not seen, and the
  tool warns when a page has almost no text in its HTML.
- It reads JSON-LD only. Microdata is detected and reported, but not read.
- Service-area businesses that do not publish a street address will see address and postcode
  warnings. That is expected: decide whether they apply to you.
- The postcode format check is for UK addresses. Other countries are skipped, not failed.
- If a site serves a bot-protection page to scripts, the tool stops and says so. Save the page
  from a browser and use `--file`.

## Development

```sh
python3 -m unittest discover -s tests -v
```

The tests serve saved HTML fixtures from a small local web server, so they need no internet
access.

## Credits

Built and maintained by [DigitalCave](https://digitalcave.uk/tools).

Author: DigitalCave (Rocky V). Released under the [MIT licence](LICENSE).
