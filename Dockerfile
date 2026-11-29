FROM python:3.12-alpine
LABEL org.opencontainers.image.title="local-seo-check" \
      org.opencontainers.image.description="Check a local business website for local SEO basics: LocalBusiness schema, NAP consistency, UK postcode, click-to-call, contact page, opening hours and geo." \
      org.opencontainers.image.url="https://digitalcave.uk/tools" \
      org.opencontainers.image.source="https://github.com/digitalcaveuk/local-seo-check" \
      org.opencontainers.image.documentation="https://local-seo-check.readthedocs.io" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.vendor="DigitalCave"
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY local_seo_check ./local_seo_check
RUN pip install --no-cache-dir . && rm -rf /app
RUN adduser -D -H checker
USER checker
WORKDIR /work
ENTRYPOINT ["local-seo-check"]
CMD ["--help"]
