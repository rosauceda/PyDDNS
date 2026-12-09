# Your branding

Drop your own logo and favicon here and point the `.env` at them:

```
BRAND_NAME=linkmyip
BRAND_LOGO=pyddns/brand/logo.svg
BRAND_FAVICON=pyddns/brand/favicon.svg
BRAND_ACCENT=#e8b75a
BRAND_URL=https://linkmyip.com
```

Paths are relative to `/static/`; absolute URLs (`https://...`) work too.
Without these the bundled linkmyip logo (`pyddns/img/logo.svg`) is used.
SVG is best; a square PNG with a transparent background also works.
For more than the accent colour, edit `../css/brand.css`.
