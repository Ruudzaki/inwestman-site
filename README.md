# InWestMan

Publisher website for **Kostiantyn Bilous, publishing as InWestMan**, with Ledglet
product information, email support and versioned English/Ukrainian/Russian legal
pages. Related delivery: [PocketLedger #1270](https://github.com/Ruudzaki/PocketLedger/issues/1270).

## Build and verify

Python 3.10+; no runtime packages, client JavaScript, remote assets or Node build.

```sh
python3 -m unittest discover -s tests -v
python3 scripts/build_site.py
python3 -m http.server 8080 --directory dist
```

Open `http://127.0.0.1:8080/`. The generated `dist/` is ignored. Source content is
under `content/`, shared page rendering under `scripts/`, and local assets under
`assets/`. This repository contains public website source only, not private app
code or user data.

CI also runs the browser verification below on every pull request and push. To run
it locally, install Playwright, Chromium and Noto Serif (`fonts-noto-core` on
Debian and Ubuntu) and serve `dist/` as above:

```sh
CHROMIUM_PATH=/usr/bin/chromium node scripts/browser_check.cjs
```

This visits every page in every language at desktop, mobile and compact/dark
sizes, checks links/overflow/network requests, and saves screenshots plus JSON
under ignored `.qa/`. It also checks that the header stays put when content
starts to overflow and that a mobile guide restores its scroll position on the
first frames after reload. Headings are checked in Noto Serif, the font Android uses in
place of Georgia. It uses a separate headless browser, not a personal profile.

## Ledglet guides

Edit each language in `content/{en,uk,ru}/guides/` and the shared labels in
`content/ui.json`. The order of each guide's sections matches its screenshot
keys in `GUIDES` in `scripts/build_site.py`. Keep the visible date and article
metadata aligned when releasing or updating the series.

Use the optional `html_title` for a shorter browser title, including the
` – Ledglet` suffix. Keep the full `title` for headings, links and social previews.

The site build checks guide labels, text, section counts, four FAQ pairs per
guide and screenshot paths in all three languages before replacing output.
The legacy privacy build skips guide data and omits the guide screenshots.

The 900 × 2000 lossless WebP files in `assets/guides/` show build 29 with fictional data.
The first two guides use manual entries. The notification guide uses one built-in
Demo sample to show Review, Use amount and the saved expense, then another
for rule preview. The final Card history is a manually entered balance check,
not evidence of a bank notification being delivered. Use only synthetic
records on an isolated profile for replacement captures.

## Content and legal versions

- `site.json` owns the origin, language list, legal version/status and effective date.
- `content/ui.json` owns translated interface, product, developer, support and website privacy copy.
- Keep the localized `/about/` profiles and the product’s Free/Pro table in sync with
  the public listing. The shared and Pro-only feature lists in `scripts/build_site.py`
  determine which columns include each feature.
- Product feature links use the same localized routes as the guide directory.
  The Google Play offer in `MobileApplication` describes the free app download.
  Pro pricing stays in Google Play.
- Add an entry under `/products/ledglet/#releases` only for a public build. Check the
  store notes and version code, retain older build anchors and translate all three
  versions together. Keep the enrollment link separate from the Play listing:
  the listing is the main install button, enrollment is the secondary link.
- `404.html` is one page in all three languages, because GitHub Pages serves the
  same file for every missing address.
- `content/{en,uk,ru}/{terms,privacy}.html` owns current app legal content.
- `content/archive/2026-11-08/` preserves the previously published privacy text;
  the manifest records source hashes. Historical documents retain their identity.
- English is the editing source. Review all three translations together; archive
  an effective legal version before replacing it, update its history entry and
  generated routes, and retain immutable snapshots.
- New app-language releases must include translated site navigation, product,
  support and legal pages, equivalent language links and version-parity checks.
  Extend `site.json`, translations, corresponding archives/routes and tests.
- Material changes need an appropriate in-app notice and explicit agreement where
  needed. That integration belongs to the app change that introduces them; this
  site does not claim an unimplemented notice or purchase-acceptance flow.

Drafts use `legal_status: draft`, no effective date, a visible non-effective banner
and `noindex`. For a privacy-only revision, `privacy_status` and
`privacy_effective_date` override the current privacy metadata so the approved
Terms keep their original date and status. The publish build refuses drafts
in either document. After the creator reviews the
actual text/translations and applicable public disclosures, record approval in the
owning PR, set an actual effective date/status and use `--publish`. A configuration
flag is not itself proof of creator approval.

Since 2026-12-10, Pro Preview and the one-time Pro
purchase work in the app (owner-confirmed 2026-12-08), and the approved privacy
policy discloses the Google Play, RevenueCat and Cloudflare purchase and Preview
processing. Checkout stays in Google Play; this site has no checkout.

## Publication

See [PUBLISHING.md](PUBLISHING.md) for Pages/domain setup, legal approval, legacy
compatibility and Console readback. The workflow builds review artifacts on PRs
and main pushes; **deployment is owner-triggered only** after the approved source
SHA and legal metadata match. Merging source does not automatically publish Terms.

## Public sources

- [Google Play trader declarations](https://support.google.com/googleplay/android-developer/answer/17594752)
- [Google User Data policy](https://support.google.com/googleplay/android-developer/answer/10144311)
- [One-time Play products](https://developer.android.com/google/play/billing/one-time-products)
- [Play refund rules](https://support.google.com/googleplay/answer/2479637)
- [Digital-content guarantees](https://europa.eu/youreurope/citizens/consumers/shopping/guarantees/index_en.htm)
- [Fair contract terms](https://europa.eu/youreurope/citizens/consumers/unfair-treatment/unfair-contract-terms/index_en.htm)

Sources checked 13 November 2026. Product decisions follow the creator-approved
brief; draft preparation does not establish seller/payment clearance.
