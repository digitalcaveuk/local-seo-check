# Usage

```text
local-seo-check --url https://example.co.uk [--contact-url URL] [--timeout 10] [--json]
local-seo-check --file page.html [--contact-url URL] [--json]
```

Give either `--url` or `--file`, not both.

## Options

| Option | Meaning |
| --- | --- |
| `--url URL` | the page to check, usually the home page or a location page. `example.co.uk` works too, https is assumed |
| `--file PATH` | check a saved HTML file instead of fetching a URL, for example a build output or a page saved from a browser |
| `--contact-url URL` | the contact page to check, instead of finding it from links and common paths |
| `--timeout SECONDS` | seconds to wait for each request (default 10) |
| `--json` | print the full report as JSON instead of text |
| `--version` | print the version and exit |
| `-h`, `--help` | show the help text and exit |

With `--file` there is no "Page loads" line, and the contact page check is skipped unless you
also give `--contact-url`.

Which page should you check? The home page is the usual start. If the business has a page per
location, check each one: the tool picks the most complete `LocalBusiness` node on the page,
so a location page with its own schema is read on its own terms.

## Example output

```text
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

The last line sums up the result: "Needs work" if anything failed, "Nearly there" if there
are only warnings, and "Local SEO basics are in place" if everything passed.

Colour is used when the output is a terminal. Set `NO_COLOR` (or `TERM=dumb`) to turn it off.

The full JSON report also includes `version`, `final_url` and `checked_at`. Extra fields by
check: `json_ld` has `blocks` and `invalid`; `local_business` has `type`; `schema_address` has
`value` (the address fields) and `missing`; `nap_on_page` has `found` and `missing`; `tel_link`
has `numbers`; `same_as` has `count` and `value`; `open_graph` has `missing`; `hreflang` has
`value` (the codes).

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

To keep the report as a build artefact, write the JSON to a file:

```sh
local-seo-check --url https://example.co.uk --json > local-seo.json
```

If a warning is expected for a site (for example a service-area business with no street
address), it does not change the exit code: only `FAIL` lines do.

## Requests it makes

- One GET for the page.
- For the contact page: up to three links from the page whose address has "contact" as a
  whole part (`/contact`, `/contact-us/` and so on) or whose link text says "contact", "get in
  touch" or "find us". If there are none, one request to a random path to see whether the site
  returns a real 404, and then, only if it does, up to ten common paths (`/contact`,
  `/contact-us`, `/contact.html` and so on) until one loads.

Every request uses the user agent `local-seo-check/VERSION (+https://github.com/digitalcaveuk/local-seo-check)`
and reads at most 3 MB.
