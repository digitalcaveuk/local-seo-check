# Install

local-seo-check needs Python 3.8 or newer and has no third party dependencies. Pick whichever
method suits you.

## pip

Install the latest version straight from the GitHub repository:

```sh
pip install git+https://github.com/digitalcaveuk/local-seo-check
```

This adds a `local-seo-check` command to your path. Check it worked:

```sh
local-seo-check --version
```

## pipx

If you prefer to keep command line tools in their own isolated environments, use
[pipx](https://pipx.pypa.io/):

```sh
pipx install git+https://github.com/digitalcaveuk/local-seo-check
```

To upgrade later:

```sh
pipx upgrade local-seo-check
```

## From a clone, without installing

```sh
git clone https://github.com/digitalcaveuk/local-seo-check
cd local-seo-check
python3 -m local_seo_check --url https://example.co.uk
```

## Docker

Build the image from a clone:

```sh
docker build -t local-seo-check .
docker run --rm local-seo-check --url https://example.co.uk
```

The image is based on `python:3.12-alpine` and runs as a non-root user. With no arguments it
prints the help text. To check a saved HTML file, mount its folder at `/work`:

```sh
docker run --rm -v "$PWD:/work:ro" local-seo-check --file index.html
```

## Certificates

Requests use Python's normal certificate checks, which are never turned off. If your Python
build has no CA certificates (some macOS installs), the tool also looks for `certifi` and the
system bundles at `/etc/ssl/cert.pem` and `/etc/ssl/certs/ca-certificates.crt`. If it still
reports an SSL certificate problem, run the "Install Certificates" command that came with
Python, or `pip install certifi`.

## Running the tests

From a clone:

```sh
python3 -m unittest discover -s tests -v
```

The tests serve saved HTML fixtures from a small local web server, so they need no internet
access.
