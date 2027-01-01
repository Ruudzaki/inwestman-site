import hashlib
import json
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from urllib.parse import unquote, urljoin, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from build_site import build_site
from build_legacy import build_legacy

SOURCE = Path(__file__).resolve().parents[1]


class Document(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags = []
        self.links = []
        self.ids = []
        self.lang = None
        self.nav_links = {}
        self.nav = None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append(tag)
        if tag == 'script' and attrs == {'type': 'application/ld+json'}:
            self.tags[-1] = 'json-ld'
        if tag == 'html':
            self.lang = attrs.get('lang')
        if tag == 'nav':
            self.nav = attrs.get('aria-label')
            self.nav_links[self.nav] = []
        if self.nav and tag == 'a' and 'href' in attrs:
            self.nav_links[self.nav].append(attrs['href'])
        if 'id' in attrs:
            self.ids.append(attrs['id'])
        for attr in ('href', 'src'):
            if attr in attrs:
                self.links.append((tag, attr, attrs[attr]))

    def handle_endtag(self, tag):
        if tag == 'nav':
            self.nav = None


class PublisherSiteTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source = Path(self.temp.name) / 'source'
        shutil.copytree(SOURCE / 'content', self.source / 'content')
        shutil.copytree(SOURCE / 'assets', self.source / 'assets')
        shutil.copyfile(SOURCE / 'favicon.ico', self.source / 'favicon.ico')
        config = json.loads((SOURCE / 'site.json').read_text())
        # Draft rejection is a fixture, not an assumption about the real release.
        config.update(legal_status='draft', effective_date=None,
                      legal_version='2026-11-13-draft-1', privacy_version='2026-11-13-draft-1')
        (self.source / 'site.json').write_text(json.dumps(config))
        self.output = Path(self.temp.name) / 'site'
        build_site(self.source, self.output)

    def test_every_page_has_equivalent_languages_and_accessible_landmarks(self):
        pages = list(self.output.rglob('index.html'))
        self.assertEqual(54, len(pages))
        for page in pages:
            text = page.read_text()
            document = Document(text)
            self.assertEqual(1, document.tags.count('h1'), page)
            self.assertIn('main', document.tags, page)
            self.assertEqual(len(document.ids), len(set(document.ids)), page)
            self.assertIn(document.lang, ('en', 'uk', 'ru'))
            self.assertEqual(3, text.count('rel="alternate" hreflang='), page)
            for tag in ('script', 'form', 'iframe', 'video'):
                self.assertNotIn(tag, document.tags, page)

    def test_main_navigation_links_to_other_pages_in_the_same_language(self):
        labels = json.loads((self.source / 'content/ui.json').read_text())
        for page in self.output.rglob('*.html'):
            route = '/' + page.relative_to(self.output).as_posix().removesuffix('index.html')
            with self.subTest(page=route):
                document = Document(page.read_text())
                lang = document.lang
                prefix = '/' if lang == 'en' else f'/{lang}/'
                links = document.nav_links[labels[lang]['menu']]
                self.assertNotIn(route, links)
                for path in ('products/ledglet/', 'guides/', 'support/'):
                    if prefix + path != route:
                        self.assertIn(prefix + path, links)

    def test_home_shows_the_app_and_links_to_the_public_listing(self):
        store = 'https://play.google.com/store/apps/details?id=uk.inwestman.pocketledger'
        translations = json.loads((self.source / 'content/ui.json').read_text())
        for lang, t in translations.items():
            with self.subTest(lang=lang):
                root = self.output / ('' if lang == 'en' else lang)
                hero = (root / 'index.html').read_text().split('class="hero"')[1].split('</section>')[0]
                self.assertIn(f'href="{store}" class="text-link">{t["install_cta"]}</a>', hero)
                self.assertIn('src="/assets/screens/01-quick-entry.webp"', hero)
                self.assertIn(f'alt="{t["screen_quick_alt"]}"', hero)
                product = (root / 'products/ledglet/index.html').read_text()
                self.assertIn(f'href="{store}" class="button">{t["install_cta"]}', product)
                beta = 'href="https://play.google.com/apps/testing/uk.inwestman.pocketledger"'
                self.assertEqual(product.count(beta), 1)
                faq = product.split('<section class="about faq">', 1)[1].split('</section>', 1)[0]
                answer = faq.split(f'<summary>{t["beta_question"]}</summary>', 1)[1].split('</details>', 1)[0]
                self.assertIn(beta, answer)
                self.assertIn(t["access_cta"], answer)

    def test_every_indexed_page_has_its_own_search_description(self):
        config = json.loads((SOURCE / 'site.json').read_text())
        (self.source / 'site.json').write_text(json.dumps(config))
        output = Path(self.temp.name) / 'published'
        build_site(self.source, output, publish=True)
        seen = {}
        for page in output.rglob('index.html'):
            html = page.read_text()
            if 'content="noindex' in html:
                continue
            text = re.search(r'<meta name="description" content="([^"]+)"', html).group(1)
            self.assertNotIn(text, seen, page)
            seen[text] = page
        self.assertEqual(36, len(seen))

    def test_text_is_never_set_below_13_pixels(self):
        css = (self.output / 'assets/site.css').read_text()
        sizes = [float(size) for size in re.findall(r'font-size: *([0-9.]+)px', css)]
        self.assertGreater(len(sizes), 20)
        self.assertGreaterEqual(min(sizes), 13)

    def test_footer_copyright_does_not_go_out_of_date(self):
        for page in self.output.rglob('*.html'):
            self.assertNotRegex(page.read_text(), r'© *20\d\d', page)

    def test_missing_page_helps_in_every_language_and_stays_out_of_search(self):
        html = (self.output / '404.html').read_text()
        document = Document(html)
        translations = json.loads((self.source / 'content/ui.json').read_text())
        self.assertEqual(1, document.tags.count('h1'))
        self.assertIn('content="noindex, nofollow"', html)
        self.assertNotIn('rel="canonical"', html)
        self.assertNotIn('rel="alternate"', html)
        self.assertNotIn('404', (self.output / 'sitemap.xml').read_text())
        for lang, t in translations.items():
            self.assertIn(t['missing_title'], html)
            self.assertIn(t['missing_text'], html)
            prefix = '/' if lang == 'en' else f'/{lang}/'
            for path in ('', 'products/ledglet/', 'support/'):
                self.assertIn(('a', 'href', prefix + path), document.links)

    def test_open_beta_link_and_preview_rate_limit_disclosure(self):
        for lang, phrase in (('en', 'rolling ten-second window'), ('uk', 'останні десять секунд'), ('ru', 'последние десять секунд')):
            with self.subTest(lang=lang):
                product = self.output / ('' if lang == 'en' else lang) / 'products/ledglet'
                self.assertIn('href="https://play.google.com/apps/testing/uk.inwestman.pocketledger"', (product / 'index.html').read_text())
                self.assertIn(phrase, (product / 'privacy/index.html').read_text())
                self.assertIn('legal-history/2026-12-10/privacy/', (product / 'legal-history/index.html').read_text())
                archive = (product / 'legal-history/2026-12-10/privacy/index.html').read_text()
                self.assertIn('data-legal-status="archived"', archive)
                self.assertIn('id="optional-app-lock"', archive)
                self.assertNotIn(phrase, archive)

    def test_paid_revocations_and_previous_preview_policy(self):
        for lang, retention, refund in (
            ('en', 'for as long as we support Pro', 'A refund alone'),
            ('uk', 'доки ми підтримуємо Pro', 'Саме по собі повернення коштів'),
            ('ru', 'пока мы поддерживаем Pro', 'Сам по себе возврат денег'),
        ):
            with self.subTest(lang=lang):
                product = self.output / ('' if lang == 'en' else lang) / 'products/ledglet'
                current = (product / 'privacy/index.html').read_text()
                self.assertIn(retention, current)
                self.assertIn(refund, current)
                self.assertIn('legal-history/2026-12-25/privacy/', (product / 'legal-history/index.html').read_text())
                previous = (product / 'legal-history/2026-12-25/privacy/index.html').read_text()
                self.assertIn('data-legal-status="archived"', previous)
                self.assertIn('Cloudflare D1', previous)
                self.assertNotIn(retention, previous)
                self.assertNotIn(refund, previous)

    def test_root_favicon_fallback(self):
        icon = (self.output / 'favicon.ico').read_bytes()
        self.assertTrue(icon.startswith(b'\x00\x00\x01\x00'))
        self.assertEqual(icon, (self.source / 'favicon.ico').read_bytes())

    def test_all_local_links_assets_and_fragment_targets_resolve(self):
        for page in self.output.rglob('*.html'):
            current = '/' + page.relative_to(self.output).as_posix()
            for tag, attr, link in Document(page.read_text()).links:
                parsed = urlsplit(urljoin('https://inwestman.uk' + current, link))
                if attr == 'src' or tag == 'link':
                    self.assertIn(parsed.netloc, ('', 'inwestman.uk'), (page, link))
                if parsed.scheme not in ('http', 'https') or parsed.netloc != 'inwestman.uk':
                    continue
                target = self.output / unquote(parsed.path).lstrip('/')
                if target.is_dir():
                    target /= 'index.html'
                self.assertTrue(target.is_file(), (page, link, target))
                if parsed.fragment:
                    self.assertIn(parsed.fragment, Document(target.read_text()).ids, (page, link))

    def test_product_discovery_and_signup_are_localized(self):
        translations = json.loads((self.source / 'content/ui.json').read_text())
        for lang, term in (('en', 'Offline Expense Tracker'), ('uk', 'облік витрат'), ('ru', 'учёт расходов')):
            with self.subTest(lang=lang):
                prefix = '' if lang == 'en' else lang + '/'
                t = translations[lang]
                page = (self.output / prefix / 'products/ledglet/index.html').read_text()
                self.assertIn(f'<title>Ledglet — {term}', page)
                self.assertIn(f'<meta name="description" content="{t["product_pitch"]}">', page)
                home = (self.output / prefix / 'index.html').read_text()
                self.assertIn(f'<meta name="description" content="{t["page_description"]}">', home)
                self.assertIn('<h1>Ledglet</h1>', page)
                self.assertIn('class="screen-strip" tabindex="0" aria-labelledby="screens-title"', page)
                self.assertIn(f'<figcaption>{t["reports_label"]}</figcaption>', page)
                self.assertIn('(Pro)', t['reports_label'])
                features = page.split(f'<h2>{t["features_title"]}</h2>')[1].split('</section>')[0]
                self.assertEqual(features.count('<h3>'), 6)
                self.assertIn(f'<h3>{t["reports_label"]}</h3>', features)
                for slug in ('track-expenses-without-bank-connection', 'multiple-currencies',
                             'bank-notification-expense-tracking'):
                    self.assertIn(f'href="/{prefix}guides/{slug}/"', features)
                self.assertLess(page.index(t['features_title']), page.index(t['comparison_text']))
                self.assertIn(f'href="/{prefix}support/" class="">{t["contact_support"]}</a>', page)
                for key in ('access_cta', 'setup_text', 'backup_note', 'feedback_note', 'preview_text'):
                    self.assertIn(t[key], page)

    def test_discovery_matches_localized_content_and_assets(self):
        names = {'en': 'Kostiantyn Bilous', 'uk': 'Костянтин Білоус', 'ru': 'Константин Белоус'}
        for path in self.output.rglob('*.html'):
            html = path.read_text()
            doc = Document(html)
            prefix = '' if doc.lang == 'en' else doc.lang + '/'
            route = str(path.relative_to(self.output)).removesuffix('index.html')
            guide = route.startswith(prefix + 'guides/')
            if not guide and route not in (prefix, prefix + 'about/', prefix + 'products/ledglet/'):
                self.assertNotIn('json-ld', doc.tags)
                continue
            with self.subTest(route=route):
                self.assertEqual(doc.tags.count('json-ld'), 1)
                data = re.search(r'<script type="application/ld\+json">(.+?)</script>', html)
                graph = {node['@type']: node for node in json.loads(data.group(1))['@graph']}
                person = graph['Person']
                self.assertEqual(names[doc.lang], person['name'])
                self.assertEqual(set(names.values()), {person['name'], *person['alternateName']})
                self.assertIn(names[doc.lang], html.split('<body')[1])
                self.assertEqual(person['brand']['@id'], graph['Brand']['@id'])
                self.assertEqual(person['@id'], graph['WebSite']['publisher']['@id'])
                url = 'https://inwestman.uk/' + route
                self.assertIn(f'property="og:url" content="{url}"', html)
                self.assertIn('name="twitter:card" content="summary_large_image"', html)
                image = re.search(r'property="og:image" content="([^"]+)"', html).group(1)
                self.assertIn(f'name="twitter:image" content="{image}"', html)
                asset = self.output / urlsplit(image).path.lstrip('/')
                self.assertEqual(asset.read_bytes()[16:24], bytes.fromhex('000004b000000276'))
                self.assertEqual(person['url'], 'https://inwestman.uk/' + prefix + 'about/')
                if route == prefix + 'about/':
                    self.assertEqual(graph['ProfilePage']['mainEntity']['@id'], person['@id'])
                    self.assertEqual(graph['ProfilePage']['url'], url)
                    self.assertIn('2016', html)
                    self.assertIn(f'href="/{prefix}products/ledglet/#releases"', html)
                    continue
                self.assertIn(f'href="/{prefix}about/"', html)
                if guide:
                    self.assertEqual(graph['BreadcrumbList']['itemListElement'][-1]['item'], url)
                    if route == prefix + 'guides/':
                        self.assertEqual(len(graph['CollectionPage']['hasPart']), 3)
                    else:
                        article = graph['Article']
                        self.assertEqual(article['author']['@id'], person['@id'])
                        self.assertEqual(article['url'], url)
                        self.assertEqual(article['inLanguage'], doc.lang)
                        self.assertIn(f'<h1>{article["headline"]}</h1>', html)
                        self.assertIn(f'<time datetime="{article["datePublished"]}">', html)
                        self.assertEqual(article['image'], [
                            'https://inwestman.uk' + src for tag, attr, src in doc.links if tag == 'img'])
                    continue
                if route == prefix:
                    for profile in person['sameAs']:
                        self.assertIn(f'href="{profile}"', html)
                    continue
                app = graph['MobileApplication']
                self.assertEqual(app['url'], url)
                self.assertEqual(app['offers']['price'], 0)
                self.assertEqual(app['offers']['url'], app['installUrl'])
                self.assertEqual(app['author']['@id'], person['@id'])
                self.assertEqual(graph['BreadcrumbList']['itemListElement'][-1]['item'], url)
                self.assertEqual(app['sameAs'], [
                    'https://play.google.com/store/apps/details?id=uk.inwestman.pocketledger',
                    'https://alternativeto.net/software/ledglet/about/',
                ])
                for target in (app['installUrl'], app['subjectOf']['url'], *app['sameAs']):
                    self.assertIn(f'href="{target}"', html)
                self.assertNotIn('aggregateRating', app)
                self.assertNotIn('temp-slug', html)
                self.assertEqual(doc.tags.count('summary'), 10)
                for service in ('RevenueCat', 'Cloudflare'):
                    self.assertIn(service, html)
                self.assertLess(html.index(app['installUrl'], html.index('<body')), html.index('<details>'))

    def test_guides_link_to_localized_examples_and_original_screens(self):
        slugs = {'track-expenses-without-bank-connection': 3, 'multiple-currencies': 3,
                 'bank-notification-expense-tracking': 7}
        sitemap = (self.output / 'sitemap.xml').read_text()
        for prefix in ('', 'uk/', 'ru/'):
            root = self.output / prefix
            base = f'/{prefix}guides/'
            for entry in ('index.html', 'products/ledglet/index.html'):
                self.assertIn(f'href="{base}"', (root / entry).read_text())
            index = (root / 'guides/index.html').read_text()
            self.assertIn(f'<loc>https://inwestman.uk{base}</loc>', sitemap)
            for slug, count in slugs.items():
                with self.subTest(prefix=prefix, slug=slug):
                    url = base + slug + '/'
                    self.assertIn(f'href="{url}"', index)
                    self.assertIn(f'<loc>https://inwestman.uk{url}</loc>', sitemap)
                    html = (root / 'guides' / slug / 'index.html').read_text()
                    title = unescape(re.search(r'<title>(.*?)</title>', html).group(1))
                    self.assertLessEqual(len(title), 70)
                    self.assertIn(f'rel="canonical" href="https://inwestman.uk{url}"', html)
                    for other in slugs.keys() - {slug}:
                        self.assertIn(f'href="{base}{other}/"', html)
                    self.assertIn(f'href="/{prefix}products/ledglet/#plans"', html)
                    self.assertEqual(html.count('<details>'), 4)
                    self.assertEqual(html.count('<figcaption>'), count)
                    self.assertIn('0.1.27', html)
                    self.assertEqual(html.count('href="https://play.google.com/apps/testing/'), 1)
                    images = re.findall(r'<img src="(/assets/guides/[^"]+)"[^>]* alt="[^"]+"', html)
                    self.assertEqual(len(set(images)), count)
                    for image in images:
                        self.assertTrue(image.startswith('/assets/guides/' + (prefix or 'en/')))
                        self.assertIn(f'<a href="{image}"><img', html)
                        data = (self.output / image.lstrip('/')).read_bytes()
                        # Lossless WebP keeps small text in the screenshots sharp.
                        self.assertEqual(data[12:16], b'VP8L')
                        size = int.from_bytes(data[21:25], 'little')
                        self.assertEqual((900, 2000), ((size & 0x3fff) + 1, (size >> 14 & 0x3fff) + 1))

    def test_malformed_guide_preserves_previous_build(self):
        path = self.source / 'content/ru/guides/notifications.json'
        original = path.read_text()
        # The generator cannot recreate this file after clearing the output.
        sentinel = self.output / 'previous-build.txt'
        sentinel.write_text('keep')
        for field, corrupt in (
            ('sections', lambda g: g['sections'].pop()),
            ('title', lambda g: g.pop('title')),
            ('summary', lambda g: g.update(summary='  ')),
            ('lead', lambda g: g.update(lead=False)),
            ('lead', lambda g: g.update(lead='\ud800')),
            ('sections', lambda g: g.update(sections=[None] * len(g['sections']))),
            ('heading', lambda g: g['sections'][-1].pop('heading')),
            ('result', lambda g: g['sections'][-1].pop('result')),
            ('paragraphs', lambda g: g['sections'][-1].update(paragraphs=['valid', None])),
            ('alt', lambda g: g['sections'][-1].update(alt=' ')),
            ('caption', lambda g: g['sections'][-1].update(caption=42)),
            ('steps', lambda g: g.update(steps='not a list')),
            ('faq', lambda g: g['faq'].pop()),
            ('faq', lambda g: g['faq'][0].pop()),
            ('faq', lambda g: g.update(faq=['ab'] * 4)),
            ('faq', lambda g: g.update(faq=[['question', ' ']] * 4)),
        ):
            with self.subTest(field=field):
                guide = json.loads(original)
                corrupt(guide)
                path.write_text(json.dumps(guide))
                with self.assertRaisesRegex(ValueError, f'ru/notifications.*{field}'):
                    build_site(self.source, self.output)
                self.assertEqual('keep', sentinel.read_text())
                self.assertTrue((self.output / 'sitemap.xml').is_file())

    def test_broken_json_and_missing_screenshot_preserve_previous_build(self):
        path = self.source / 'content/uk/guides/accounts.json'
        original = path.read_text()
        sentinel = self.output / 'previous-build.txt'
        sentinel.write_text('keep')
        path.write_text('{')
        with self.assertRaisesRegex(ValueError, 'Invalid guide uk/accounts'):
            build_site(self.source, self.output)
        self.assertEqual('keep', sentinel.read_text())
        path.write_text(original)
        (self.source / 'assets/guides/uk/start.webp').unlink()
        with self.assertRaisesRegex(ValueError, 'Missing guide screenshot: uk/start'):
            build_site(self.source, self.output)
        self.assertEqual('keep', sentinel.read_text())

    def test_invalid_guide_labels_only_block_the_main_site(self):
        path = self.source / 'content/ui.json'
        labels = json.loads(path.read_text())
        sentinel = self.output / 'previous-build.txt'
        sentinel.write_text('keep')
        for lang in ('uk', 'en', 'ru'):
            del labels[lang]['guide_more']
            path.write_text(json.dumps(labels))
            with self.assertRaisesRegex(ValueError, 'guide_more'):
                build_site(self.source, self.output)
            self.assertEqual('keep', sentinel.read_text())
            build_legacy(self.source, Path(self.temp.name) / 'legacy', preview=True)

    def test_legacy_preview_does_not_require_guides(self):
        output = Path(self.temp.name) / 'legacy'
        for lang in ('en', 'uk', 'ru'):
            shutil.rmtree(self.source / 'content' / lang / 'guides')
        shutil.rmtree(self.source / 'assets/guides')
        build_legacy(self.source, output, preview=True)
        for prefix in ('', 'uk', 'ru'):
            self.assertTrue((output / prefix / 'index.html').is_file())
        with self.assertRaisesRegex(ValueError, 'Missing guide'):
            build_site(self.source, self.output)

    def test_release_and_plan_details_in_each_language(self):
        translations = json.loads((self.source / 'content/ui.json').read_text())
        sitemap = (self.output / 'sitemap.xml').read_text()
        for lang, yes, no in [('en', 'Yes', 'No'), ('uk', 'Так', 'Ні'), ('ru', 'Да', 'Нет')]:
            with self.subTest(lang=lang):
                prefix = '' if lang == 'en' else lang + '/'
                self.assertIn(f'<loc>https://inwestman.uk/{prefix}about/</loc>', sitemap)
                page = (self.output / prefix / 'products/ledglet/index.html').read_text()
                self.assertIn('id="build-29"', page)
                self.assertIn('Ledglet 0.1.27', page)
                self.assertIn(translations[lang]['backup_change'], page)
                self.assertIn(translations[lang]['category_change'], page)
                self.assertIn('aria-labelledby="plans"', page)
                self.assertEqual(3, page.count('scope="col"'))
                rows = re.findall(r'<th scope="row">(.+?)</th><td>(.+?)</td><td>(.+?)</td>', page)
                expected = {translations[lang][k + '_row']: (yes, yes)
                            for k in ('manual', 'accounts', 'balance', 'transfers', 'backups')}
                expected.update({translations[lang][k + '_row']: (no, yes)
                                 for k in ('rules', 'reports', 'budgets')})
                self.assertEqual(len(expected), len(rows))
                self.assertEqual(expected, {k: (free, pro) for k, free, pro in rows})

    def test_translated_metadata_cannot_close_a_data_block(self):
        path = self.source / 'content/ui.json'
        data = json.loads(path.read_text())
        data['uk']['author'] = '</script><script>alert(1)</script>'
        path.write_text(json.dumps(data))
        build_site(self.source, self.output)
        home = (self.output / 'index.html').read_text()
        self.assertEqual(home.count('</script>'), 1)
        self.assertIn(r'\u003c/script>', home)

    def test_support_explains_safe_bug_reports_in_each_language(self):
        translations = json.loads((self.source / 'content/ui.json').read_text())
        for lang, t in translations.items():
            prefix = '' if lang == 'en' else lang + '/'
            page = (self.output / prefix / 'support/index.html').read_text()
            with self.subTest(lang=lang):
                self.assertIn(f'<title>{t["support_title"]}</title>', page)
                self.assertIn('href="mailto:support@inwestman.uk"', page)
                for heading, paragraph in (('support_report', 'support_guidance'),
                                           ('support_private', 'support_safety')):
                    self.assertIn(f'<h2>{t[heading]}</h2><p>{t[paragraph]}</p>', page)

    def test_product_page_shows_demo_screenshots_with_translated_alt_text(self):
        alts = {}
        for lang in ('en', 'uk', 'ru'):
            prefix = '' if lang == 'en' else lang + '/'
            page = (self.output / prefix / 'products/ledglet/index.html').read_text()
            images = re.findall(r'<img src="/assets/screens/([0-9a-z-]+)\.webp"[^>]* alt="([^"]+)"', page)
            self.assertEqual(5, len(images), lang)
            for name, _ in images:
                self.assertTrue((self.output / f'assets/screens/{name}.webp').is_file(), name)
            alts[lang] = [alt for _, alt in images]
            self.assertIn('aria-labelledby="screens-title"', page)
        self.assertNotEqual(alts['en'], alts['uk'])
        self.assertNotEqual(alts['en'], alts['ru'])

    def test_legal_drafts_do_not_fabricate_approval_effective_date_or_checkout(self):
        for lang in ('en', 'uk', 'ru'):
            prefix = '' if lang == 'en' else lang + '/'
            terms = (self.output / prefix / 'products/ledglet/terms/index.html').read_text()
            self.assertIn('2026-11-13-draft-1', terms)
            self.assertIn('data-legal-status="draft"', terms)
            self.assertIn('noindex', terms)
            self.assertNotIn('$5.99', terms)
            self.assertEqual(11, terms.count('<h2 id='))
        with self.assertRaisesRegex(ValueError, 'approval'):
            build_site(self.source, Path(self.temp.name) / 'published', publish=True)

    def test_approved_release_has_a_real_effective_date_and_current_history(self):
        source = self.source
        config = json.loads((SOURCE / 'site.json').read_text())
        config.update(legal_status='approved', effective_date='2026-11-14',
                      legal_version='2026-11-14', privacy_version='2026-11-14.1',
                      privacy_status='approved', privacy_effective_date='2026-11-15')
        (source / 'site.json').write_text(json.dumps(config))
        output = Path(self.temp.name) / 'approved-site'
        build_site(source, output, publish=True)
        terms = (output / 'products/ledglet/terms/index.html').read_text()
        self.assertIn('data-legal-status="approved"', terms)
        self.assertIn('<dd>2026-11-14</dd>', terms)
        self.assertNotIn('<dd>2026-11-14.1</dd>', terms)
        self.assertNotIn('Draft for review', terms)
        privacy = (output / 'products/ledglet/privacy/index.html').read_text()
        self.assertIn('<dd>2026-11-14.1</dd>', privacy)
        self.assertIn('<dd>2026-11-15</dd>', privacy)
        history = (output / 'products/ledglet/legal-history/index.html').read_text()
        self.assertIn('Current version', history)
        self.assertNotIn('Current review draft', history)

    def test_privacy_only_draft_keeps_terms_approved_and_blocks_publication(self):
        config = json.loads((SOURCE / 'site.json').read_text())
        config.update(legal_status='approved', effective_date='2026-11-14',
                      privacy_status='draft', privacy_effective_date=None)
        (self.source / 'site.json').write_text(json.dumps(config))
        output = build_site(self.source, self.output)
        product = output / 'products/ledglet'
        self.assertIn('data-legal-status="approved"', (product / 'terms/index.html').read_text())
        self.assertIn('data-legal-status="draft"', (product / 'privacy/index.html').read_text())
        self.assertIn('Current review draft', (product / 'legal-history/index.html').read_text())
        self.assertNotIn('/products/ledglet/privacy/</loc>', (output / 'sitemap.xml').read_text())
        with self.assertRaisesRegex(ValueError, 'approval'):
            build_site(self.source, Path(self.temp.name) / 'published', publish=True)

    def test_legacy_preview_preserves_language_entry_paths_and_cname(self):
        output = Path(self.temp.name) / 'legacy'
        build_legacy(self.source, output, preview=True)
        self.assertFalse((output / 'assets/guides').exists())
        self.assertEqual('privacy.inwestman.uk', (output / 'CNAME').read_text().strip())
        for lang in ('en', 'uk', 'ru'):
            target = output / ('' if lang == 'en' else lang) / 'index.html'
            document = Document(target.read_text())
            self.assertEqual(lang, document.lang)
            for tag, attr, url in document.links:
                if tag == 'a' and not url.startswith(('#', 'mailto:')):
                    self.assertTrue(url.startswith('https://'), url)
            self.assertTrue((output / 'assets/site.css').is_file())
        with self.assertRaisesRegex(ValueError, 'approval'):
            build_legacy(self.source, Path(self.temp.name) / 'unapproved-legacy')

    def test_output_ownership_prevents_deleting_unrelated_files(self):
        unrelated = Path(self.temp.name) / 'unrelated'
        unrelated.mkdir()
        (unrelated / 'keep.txt').write_text('preserve')
        with self.assertRaisesRegex(ValueError, 'ownership'):
            build_site(SOURCE, unrelated)
        self.assertEqual('preserve', (unrelated / 'keep.txt').read_text())
        with self.assertRaises(ValueError):
            build_site(SOURCE, SOURCE)

    def test_missing_translation_blocks_generation(self):
        source = self.source
        data = json.loads((source / 'content/ui.json').read_text())
        del data['uk']['terms']
        (source / 'content/ui.json').write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, 'translation'):
            build_site(source, Path(self.temp.name) / 'incomplete')

    def test_original_privacy_versions_are_preserved_byte_for_byte_in_source(self):
        manifest = json.loads((SOURCE / 'content/archive/manifest.json').read_text())
        for path, expected in manifest.items():
            self.assertEqual(expected, hashlib.sha256((SOURCE / path).read_bytes()).hexdigest())
        for lang in ('en', 'uk', 'ru'):
            current = (SOURCE / f'content/{lang}/privacy.html').read_text()
            original = (SOURCE / f'content/archive/2026-11-08/{lang}/privacy.html').read_text()
            original_headings = re.findall(r'<h2>(.*?)</h2>', original)
            current_headings = re.findall(r'<h2>(.*?)</h2>', current)
            self.assertEqual(
                original_headings,
                [heading for heading in current_headings if heading in original_headings],
            )
            for endpoint in (
                'bank.gov.ua', 'api.frankfurter', 'support@inwestman.uk',
                'https://www.revenuecat.com/privacy/', 'https://www.cloudflare.com/privacypolicy/',
                'https://policies.google.com/privacy',
            ):
                self.assertIn(endpoint, current)

    def test_country_disclosure_is_in_current_policy_and_previous_version_is_archived(self):
        country_disclosures = {
            'en': 'RevenueCat discards the IP address and keeps the country',
            'uk': 'RevenueCat видаляє IP-адресу та зберігає відомості про країну',
            'ru': 'RevenueCat удаляет IP-адрес и сохраняет сведения о стране',
        }
        for lang, disclosure in country_disclosures.items():
            with self.subTest(lang=lang):
                prefix = '' if lang == 'en' else f'{lang}/'
                product = self.output / prefix / 'products/ledglet'
                current = (product / 'privacy/index.html').read_text()
                previous = (product / 'legal-history/2026-11-24/privacy/index.html').read_text()
                self.assertIn(disclosure, current)
                self.assertNotIn(disclosure, previous)
                self.assertIn('data-legal-status="archived"', previous)
                self.assertIn('<dd>2026-11-24</dd>', previous)
                country = (product / 'legal-history/2026-11-24.1/privacy/index.html').read_text()
                self.assertIn(disclosure, country)
                self.assertIn('<dd>2026-11-24.1</dd>', country)
                self.assertIn('<dd>2026-11-24</dd>', country)
                self.assertNotIn('google-play-reviewer-access', country)
                self.assertIn('id="google-play-reviewer-access"', current)
                self.assertIn('href="#google-play-reviewer-access"', current)

    def test_app_lock_disclosure_is_in_current_policy_and_previous_version_is_archived(self):
        app_lock_disclosures = {
            'en': 'Android handles your PIN, pattern, password and biometrics.',
            'uk': 'Android обробляє ваш PIN-код, графічний ключ, пароль і біометричні дані.',
            'ru': 'Android обрабатывает ваш PIN-код, графический ключ, пароль и биометрические данные.',
        }
        for lang, disclosure in app_lock_disclosures.items():
            with self.subTest(lang=lang):
                prefix = '' if lang == 'en' else f'{lang}/'
                product = self.output / prefix / 'products/ledglet'
                current = (product / 'privacy/index.html').read_text()
                self.assertIn(disclosure, current)
                self.assertIn('id="optional-app-lock"', current)
                self.assertIn('href="#optional-app-lock"', current)
                reviewer = (product / 'legal-history/2026-12-03/privacy/index.html').read_text()
                self.assertNotIn(disclosure, reviewer)
                self.assertNotIn('optional-app-lock', reviewer)
                self.assertIn('id="google-play-reviewer-access"', reviewer)
                self.assertIn('data-legal-status="archived"', reviewer)
                self.assertIn('<dd>2026-12-03</dd>', reviewer)
                history = (product / 'legal-history/index.html').read_text()
                self.assertIn('legal-history/2026-12-03/privacy/', history)


if __name__ == '__main__':
    unittest.main()
