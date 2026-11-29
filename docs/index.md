# local-seo-check

**local-seo-check** is a small, free command line tool that checks one page of a local business
website for the local SEO basics and prints a clear report.

It reads the page's own HTML and JSON-LD and answers the questions that matter for a local
business:

- Is there `LocalBusiness` schema (or a subtype such as `Plumber`, `Dentist` or `Restaurant`), and is it valid JSON?
- Does it carry a name, a full postal address and a phone number?
- Do the postcode and phone number in the schema also appear in the text visitors see?
- Does the click-to-call `tel:` link dial the same number as the schema?
- Is the UK postcode a valid format?
- Is there a contact page, and does it show the same address and phone?
- Are opening hours and geo coordinates in the schema?
- Does the title or meta description mention the town in the address?

It also reports, for information, map embeds and links, `sameAs` profiles, Open Graph tags and
hreflang.

- No dependencies beyond the Python standard library.
- Runs anywhere Python 3.8 or newer runs, or as a Docker image.
- Never calls Google or any other API: everything it reports can be checked in the page source.
- One command, a readable report and a sensible exit code, so it fits into CI and deploy scripts.
- Open source under the MIT licence.

## Why it exists

Local search leans on a business's details being clear and consistent: the same name, address
and phone number in the structured data, on the page and in the click-to-call link. On small
business sites those details drift. A phone number changes in the footer but not in the schema,
a theme ships a placeholder `tel:` link, a plugin writes an empty `PostalAddress`, or one stray
comma means search engines ignore the whole JSON-LD block. None of this shows when you look at
the page in a browser.

local-seo-check is deliberately small. It is not a rank tracker and it does not look at Google
Business Profile, reviews or citations. It checks what the website itself says.

## Quick start

Install it from GitHub with pip:

```sh
pip install git+https://github.com/digitalcaveuk/local-seo-check
```

Then point it at a local business site:

```sh
local-seo-check --url https://example.co.uk
```

Or check a saved page or a build output:

```sh
local-seo-check --file public/index.html
```

You get one line per check, marked `PASS`, `WARN`, `FAIL` or `INFO`, and a summary. The exit
code is `1` if anything failed and `0` otherwise.

## Next steps

- [Install](install.md): pip, pipx, a local clone or Docker.
- [Usage](usage.md): options, example output, JSON, exit codes and CI.
- [Checks](checks.md): exactly how each check decides.
- [About](about.md): who builds it and how to contribute.
