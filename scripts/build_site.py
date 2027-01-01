#!/usr/bin/env python3
"""Render versioned publisher pages; publishing requires approved legal metadata."""
import argparse
from datetime import date
from html import escape
import json
from pathlib import Path
import re
import shutil

GITHUB = 'https://github.com/Ruudzaki'
MEDIUM = 'https://sharpassembly.medium.com/'
DEV = 'https://dev.to/ruudzaki'
STORY = MEDIUM + 'how-i-built-an-ai-software-factory-with-codex-and-claude-code-d64a1ccab639'
STORE = 'https://play.google.com/store/apps/details?id=uk.inwestman.pocketledger'
ALTERNATIVETO = 'https://alternativeto.net/software/ledglet/about/'
BETA = 'https://play.google.com/apps/testing/uk.inwestman.pocketledger'


ARCHIVED_PRIVACY = {
    'archive': '2026-11-08',
    'previous_privacy': '2026-11-24',
    'country_privacy': '2026-11-24.1',
    'reviewer_privacy': '2026-12-03',
    'lock_privacy': '2026-12-10',
    'preview_privacy': '2026-12-25',
}
CURRENT_PRIVACY_PAGES = ('privacy', 'history')
SHARED_FEATURES = ('manual', 'accounts', 'balance', 'transfers', 'backups')
PRO_FEATURES = ('rules', 'reports', 'budgets')
PRODUCT_FEATURES = ('quick', 'accounts', 'history', 'reports', 'data', 'demo')
PRODUCT_SCREENS = (
    ('01-quick-entry', 'screen_quick'),
    ('03-history', 'screen_history'),
    ('05-reports', 'screen_reports'),
    ('06-multi-currency', 'screen_currency'),
    ('07-budgets', 'screen_budgets'),
)
GUIDE_DATE = '2026-12-29'
GUIDE_LABELS = {
    'guides', 'guides_title', 'guides_intro', 'guides_description', 'guide_role', 'guide_date',
    'guide_note', 'guide_check', 'guide_more', 'guide_faq', 'guide_access',
}
GUIDES = {
    'accounts': ('track-expenses-without-bank-connection', ('start', 'withdraw', 'day')),
    'currencies': ('multiple-currencies', ('exchange', 'expense', 'foreign')),
    'notifications': ('bank-notification-expense-tracking', (
        'sample', 'review', 'amount', 'recorded', 'teach', 'match', 'check',
    )),
}
DISCOVERY_PAGES = ('home', 'profile', 'product', 'guides', *GUIDES)
ROUTES = {
    'guides': 'guides',
    **{key: 'guides/' + slug for key, (slug, _) in GUIDES.items()},
    'home': '', 'profile': 'about', 'product': 'products/ledglet', 'support': 'support',
    'website_privacy': 'privacy', 'privacy': 'products/ledglet/privacy',
    'terms': 'products/ledglet/terms', 'history': 'products/ledglet/legal-history',
    **{
        page: f'products/ledglet/legal-history/{version}/privacy'
        for page, version in ARCHIVED_PRIVACY.items()
    },
}


def route(lang, page):
    if page == 'not_found':  # GitHub Pages serves one 404 file for every address.
        page = 'home'
    parts = ([lang] if lang != 'en' else []) + ([ROUTES[page]] if ROUTES[page] else [])
    return '/' + '/'.join(parts) + ('/' if parts else '')


def link(url, label, css=''):
    return f'<a href="{escape(url, quote=True)}" class="{css}">{label}</a>'


def privacy_approval(config):
    return (
        config.get('privacy_status', config['legal_status']),
        config.get('privacy_effective_date', config['effective_date']),
    )


def guide_image(lang, key):
    return f'/assets/guides/{lang}/{key}.webp'


def require_guide_text(name, value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'Invalid guide {name}: {field} must be nonempty text')
    # JSON escapes can decode to an unpaired surrogate that fails at write time.
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as error:
        raise ValueError(f'Invalid guide {name}: {field} contains invalid Unicode') from error


def validate_guide(article, name, section_count):
    def require_list(value, field):
        if not isinstance(value, list) or not value:
            raise ValueError(f'Invalid guide {name}: {field} must be a nonempty list')
        return value

    if not isinstance(article, dict):
        raise ValueError(f'Invalid guide {name}: expected an object')
    for field in ('title', 'summary', 'lead'):
        require_guide_text(name, article.get(field), field)
    if 'html_title' in article:
        require_guide_text(name, article['html_title'], 'html_title')
    sections = require_list(article.get('sections'), 'sections')
    if len(sections) != section_count:
        raise ValueError(f'Incomplete guide: {name} needs {section_count} sections')
    for i, section in enumerate(sections):
        prefix = f'sections[{i}]'
        if not isinstance(section, dict):
            raise ValueError(f'Invalid guide {name}: {prefix} must be an object')
        for field in ('heading', 'result', 'alt', 'caption'):
            require_guide_text(name, section.get(field), f'{prefix}.{field}')
        for j, paragraph in enumerate(require_list(section.get('paragraphs'), f'{prefix}.paragraphs')):
            require_guide_text(name, paragraph, f'{prefix}.paragraphs[{j}]')
    for i, step in enumerate(require_list(article.get('steps'), 'steps')):
        require_guide_text(name, step, f'steps[{i}]')
    faq = require_list(article.get('faq'), 'faq')
    if len(faq) != 4:
        raise ValueError(f'Invalid guide {name}: faq needs four question and answer pairs')
    for i, pair in enumerate(faq):
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError(f'Invalid guide {name}: faq[{i}] needs a question and answer')
        require_guide_text(name, pair[0], f'faq[{i}].question')
        require_guide_text(name, pair[1], f'faq[{i}].answer')


def read_guides(source, lang):
    articles = {}
    for page, (_, images) in GUIDES.items():
        name = f'{lang}/{page}'
        path = source / f'content/{lang}/guides/{page}.json'
        if not path.is_file():
            raise ValueError(f'Missing guide: {name}')
        try:
            article = json.loads(path.read_text())
        except json.JSONDecodeError as error:
            raise ValueError(f'Invalid guide {name}: {error}') from error
        validate_guide(article, name, len(images))
        for key in images:
            if not (source / guide_image(lang, key).lstrip('/')).is_file():
                raise ValueError(f'Missing guide screenshot: {lang}/{key}')
        articles[page] = article
    return articles


def guide_page(lang, page, t):
    index = route(lang, 'guides')
    product = route(lang, 'product')
    author = link(route(lang, 'profile'), escape(t['author']))
    credit = f'<p class="guide-credit">{author} · {t["guide_role"]} · <time datetime="{GUIDE_DATE}">{t["guide_date"]}</time></p>'
    app_links = link(product, 'Ledglet') + link(product + '#plans', t['offer_title'])
    if page == 'notifications':
        app_links += link(route(lang, 'privacy'), t['privacy'])
    links = f'<div class="link-row">{app_links}{link(BETA, t["access_cta"])}</div>'
    if page == 'guides':
        rows = []
        for i, (key, article) in enumerate(t['articles'].items(), 1):
            image = guide_image(lang, GUIDES[key][1][0])
            rows.append(f'''<li><div><span class="feature-number">{i:02}</span>
<h2>{link(route(lang, key), escape(article['title']))}</h2><p>{escape(article['summary'])}</p></div>
<img src="{image}" width="900" height="2000" alt="" loading="lazy"></li>''')
        return t['guides_title'], f'''<section class="page-intro guide-intro">
<p class="eyebrow">{link(route(lang, 'home'), 'InWestMan')} / {t['guides']}</p>
<h1>{t['guides_title']}</h1><p class="lead">{t['guides_intro']}</p>{credit}</section>
<ol class="guide-list">{"".join(rows)}</ol>
<section class="about"><h2>Ledglet</h2><div><p>{t['guide_access']}</p>{links}</div></section>'''

    article = t['articles'][page]
    contents, chapters = [], []
    for i, (section, key) in enumerate(zip(article['sections'], GUIDES[page][1]), 1):
        heading = escape(section['heading'])
        contents.append(f'<li>{link("#" + key, heading)}</li>')
        paragraphs = ''.join(f'<p>{escape(p)}</p>' for p in section['paragraphs'])
        image = guide_image(lang, key)
        chapters.append(f'''<section class="guide-step" id="{key}">
<div><span class="feature-number" aria-hidden="true">{i:02}</span><h2>{heading}</h2>
{paragraphs}<p class="guide-result">{escape(section['result'])}</p></div>
<figure><a href="{image}"><img src="{image}" width="900" height="2000" loading="lazy" decoding="async" alt="{escape(section['alt'])}"></a>
<figcaption>{escape(section['caption'])}</figcaption></figure></section>''')
    checklist = ''.join(f'<li>{escape(text)}</li>' for text in article['steps'])
    questions = ''.join(f'<details><summary>{escape(q)}</summary><p>{escape(a)}</p></details>'
                        for q, a in article['faq'])
    related = ''.join(f'<li>{link(route(lang, key), escape(other["title"]))}</li>'
                      for key, other in t['articles'].items() if key != page)
    return article['title'] + ' – Ledglet', f'''<article class="guide">
<header class="page-intro guide-intro"><p class="eyebrow">{link(route(lang, 'home'), 'InWestMan')} / {link(index, t['guides'])}</p>
<h1>{escape(article['title'])}</h1><p class="lead">{escape(article['lead'])}</p>{credit}</header>
<div class="guide-overview"><nav aria-label="{t['contents']}"><ol>{"".join(contents)}</ol></nav>
<p>Ledglet 0.1.27 · {t['build_label']} 29<br>{t['guide_note']}</p></div>
{"".join(chapters)}
<section class="about"><h2>{t['guide_check']}</h2><div><ul>{checklist}</ul>{links}</div></section>
<section class="about faq"><h2>{t['guide_faq']}</h2><div>{questions}</div></section></article>
<section class="about"><h2>{link(index, t['guide_more'])}</h2><ul class="guide-more">{related}</ul></section>'''


def metadata(source, publish):
    config = json.loads((source / 'site.json').read_text())
    translations = json.loads((source / 'content/ui.json').read_text())
    languages = config['languages']
    if languages != ['en', 'uk', 'ru'] or set(translations) != set(languages):
        raise ValueError('Complete supported language translations are required')
    shared_keys = translations['en'].keys() - GUIDE_LABELS
    for lang in languages:
        if translations[lang].keys() - GUIDE_LABELS != shared_keys:
            raise ValueError(f'Incomplete translation: {lang}')
        for doc in ('privacy', 'terms'):
            if not (source / f'content/{lang}/{doc}.html').is_file():
                raise ValueError(f'Missing legal translation: {lang}/{doc}')
    for status, effective in ((config['legal_status'], config['effective_date']), privacy_approval(config)):
        if status not in ('draft', 'approved'):
            raise ValueError('Unknown legal approval status')
        if publish and (status != 'approved' or not effective):
            raise ValueError('Creator legal-text approval and an effective date are required before publication')
        if status == 'draft' and effective:
            raise ValueError('A draft cannot claim an effective date')
        if effective:
            date.fromisoformat(effective)
    return config, translations


def legal_article(content, label):
    headings = []
    next_section = 1

    def heading(match):
        nonlocal next_section
        identifier, title = match.groups()
        if identifier is None:
            identifier = f'section-{next_section}'
            next_section += 1
        headings.append((identifier, title))
        return f'<h2 id="{identifier}">{title}</h2>'

    content = re.sub(r'<h2(?: id="([a-z0-9-]+)")?>(.*?)</h2>', heading, content, flags=re.S)
    toc = ''.join(f'<li>{link("#" + identifier, title)}</li>' for identifier, title in headings)
    return f'<div class="legal-layout"><aside class="contents"><details open><summary>{label}</summary><ol>{toc}</ol></details></aside><article class="legal-copy">{content}</article></div>'


def discovery_metadata(origin, lang, page, title, description, translations):
    if page not in DISCOVERY_PAGES:
        return ''
    t = translations[lang]
    home = origin + route(lang, 'home')
    url = origin + route(lang, page)
    share = 'home' if page in ('home', 'profile') else 'product'
    image = f'{origin}/assets/share-{share}.png'
    label = 'Ledglet' if share == 'product' else 'InWestMan'
    person = origin + '/#developer'
    brand = origin + '/#brand'
    graph = [
        {'@type': 'Person', '@id': person, 'name': t['author'], 'url': origin + route(lang, 'profile'),
         'alternateName': [v['author'] for code, v in translations.items() if code != lang],
         'sameAs': [GITHUB, MEDIUM, DEV], 'brand': {'@id': brand}},
        {'@type': 'Brand', '@id': brand, 'name': 'InWestMan', 'url': origin + '/'},
        {'@type': 'WebSite', '@id': origin + '/#website', 'name': 'InWestMan',
         'url': origin + '/', 'inLanguage': list(translations), 'publisher': {'@id': person}},
    ]
    if page == 'profile':
        graph.append({'@type': 'ProfilePage', 'url': url, 'inLanguage': lang,
                      'mainEntity': {'@id': person}})
    if page == 'product':
        graph.extend([
            {'@type': 'MobileApplication', '@id': origin + '/products/ledglet/#app',
             'name': 'Ledglet', 'operatingSystem': 'Android', 'applicationCategory': 'FinanceApplication',
             'description': description, 'url': url, 'image': image, 'installUrl': STORE,
             'offers': {'@type': 'Offer', 'price': 0, 'url': STORE},
             'sameAs': [STORE, ALTERNATIVETO],
             'author': {'@id': person}, 'publisher': {'@id': person}, 'subjectOf': {'@type': 'Article', 'url': STORY}},
            {'@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': 'InWestMan', 'item': home},
                {'@type': 'ListItem', 'position': 2, 'name': 'Ledglet', 'item': url},
            ]},
        ])
    if page == 'guides' or page in GUIDES:
        index = origin + route(lang, 'guides')
        trail = [('InWestMan', home), (t['guides'], index)]
        if page in GUIDES:
            headline = t['articles'][page]['title']
            trail.append((headline, url))
            graph.append({
                '@type': 'Article', 'headline': headline, 'description': description,
                'url': url, 'mainEntityOfPage': url, 'inLanguage': lang,
                'author': {'@id': person}, 'publisher': {'@id': person},
                'datePublished': GUIDE_DATE, 'dateModified': GUIDE_DATE,
                'isPartOf': {'@type': 'CollectionPage', 'url': index},
                'image': [origin + guide_image(lang, key) for key in GUIDES[page][1]],
            })
        else:
            graph.append({'@type': 'CollectionPage', 'name': title, 'url': index,
                          'inLanguage': lang, 'hasPart': [
                              {'@type': 'Article', 'url': origin + route(lang, key), 'headline': a['title']}
                              for key, a in t['articles'].items()]})
        graph.append({'@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': i, 'name': name, 'item': target}
            for i, (name, target) in enumerate(trail, 1)]})
    # Data only. Never let a translated string terminate the JSON-LD script element.
    data = json.dumps({'@context': 'https://schema.org', '@graph': graph}, ensure_ascii=False)
    social = {
        'og:type': 'article' if page in GUIDES else 'website', 'og:site_name': 'InWestMan', 'og:url': url, 'og:title': title,
        'og:description': description, 'og:image': image, 'og:image:alt': label,
        'og:image:width': '1200', 'og:image:height': '630',
        'og:locale': {'en': 'en_US', 'uk': 'uk_UA', 'ru': 'ru_RU'}[lang],
        'twitter:card': 'summary_large_image', 'twitter:image': image, 'twitter:image:alt': label,
        'twitter:title': title, 'twitter:description': description,
    }
    tags = []
    for key, value in social.items():
        attr = 'property' if key.startswith('og:') else 'name'
        tags.append(f'<meta {attr}="{key}" content="{escape(value, quote=True)}">')
    safe_data = data.replace('<', r'\u003c')
    tags.append(f'<script type="application/ld+json">{safe_data}</script>')
    return '\n'.join(tags)


def product_features(lang, t):
    guides = {'quick': 'accounts', 'accounts': 'currencies', 'demo': 'notifications'}
    cards = []
    for number, key in enumerate(PRODUCT_FEATURES, 1):
        guide = guides.get(key)
        example = link(route(lang, guide), escape(t[guide + '_guide']), 'text-link') if guide else ''
        cards.append(f'<div><span class="feature-number">{number:02}</span>'
                     f'<h3>{t[key + "_label"]}</h3><p>{t[key + "_text"]}</p>{example}</div>')
    return ''.join(cards)


def feature_table(t):
    rows = []
    for key in SHARED_FEATURES + PRO_FEATURES:
        free = 'yes' if key in SHARED_FEATURES else 'no'
        rows.append(f'<tr><th scope="row">{escape(t[key + "_row"])}</th>'
                    f'<td>{t[free]}</td><td>{t["yes"]}</td></tr>')
    return (f'<table class="comparison" aria-labelledby="plans"><thead><tr>'
            f'<th scope="col">{t["feature_heading"]}</th><th scope="col">{t["free_title"]}</th>'
            f'<th scope="col">{t["pro_title"]}</th></tr></thead><tbody>{"".join(rows)}</tbody></table>')


def product_answer(question, answer):
    paragraphs = ''.join(f'<p>{escape(p)}</p>' for p in answer.split('\n\n'))
    return f'<details><summary>{escape(question)}</summary>{paragraphs}</details>'


def page_body(source, lang, page, translations, config):
    t = translations[lang]
    product = route(lang, 'product')
    support = route(lang, 'support')
    profile = route(lang, 'profile')
    privacy = route(lang, 'privacy')
    terms = route(lang, 'terms')
    badge = f'<span class="badge">{t["beta"]}</span>'
    mark = '<img src="/assets/ledglet.svg" width="108" height="108" alt="">'
    legal_links = f'<div class="link-row">{link(privacy, t["privacy"])}{link(terms, t["terms"])}{link(route(lang, "history"), t["history"])}</div>'
    if page == 'guides' or page in GUIDES:
        return guide_page(lang, page, t)
    if page == 'home':
        title = t['hero']
        body = f'''<section class="hero"><div><p class="eyebrow">{t['eyebrow']}</p><h1>{title}</h1><p class="lead">{t['intro']}</p><div class="actions">{link(product, t['explore'] + ' <span aria-hidden="true">→</span>', 'button')}{link(STORE, t['install_cta'], 'text-link')}</div></div><div class="hero-art"><div class="art-grid" aria-hidden="true"></div><img class="hero-screen" src="/assets/screens/01-quick-entry.webp" width="540" height="1200" fetchpriority="high" alt="{escape(t['screen_quick_alt'], quote=True)}"></div></section>
<section class="product-section" id="products"><div class="product-card"><div class="product-copy"><p class="eyebrow">{t['product_tag']}</p><h2>Ledglet {badge}</h2><h3>{t['product_title']}</h3><p>{t['product_intro']}</p>{link(product, t['product_cta'] + ' <span aria-hidden="true">→</span>', 'text-link')}</div><div class="product-art" aria-hidden="true">{mark}<span>Ledglet</span><div class="art-rules"><i></i><i></i><i></i></div></div></div></section>
<section class="about" id="developer"><p class="eyebrow">{t['about_label']}</p><div><h2>{t['author']}</h2><p>{t['about_text']}</p><div class="link-row">{link(profile, t['profile_link'])}{link(MEDIUM, 'Medium')}{link(DEV, 'DEV')}{link(GITHUB, 'GitHub')}{link(support, t['contact'] + ' <span aria-hidden="true">→</span>')}</div></div></section>'''
        return t['home_title'], body
    if page == 'not_found':
        def message(copy, code, tag, css=''):
            links = (link(route(code, 'home'), copy['home']) + link(route(code, 'product'), 'Ledglet')
                     + link(route(code, 'support'), copy['support']))
            return (f'<{tag}>{copy["missing_title"]}</{tag}><p class="{css}">{copy["missing_text"]}</p>'
                    f'<div class="link-row">{links}</div>')
        others = ''.join(f'<section lang="{code}">{message(copy, code, "h2")}</section>'
                         for code, copy in translations.items() if code != lang)
        return t['missing_title'], (f'<section class="page-intro"><p class="eyebrow">404</p>{message(t, lang, "h1", "lead")}</section>'
                                    f'<div class="reading-copy">{others}</div>')
    if page == 'profile':
        return t['profile_title'], f'''<section class="page-intro"><p class="eyebrow">INWESTMAN / {t['about_label']}</p><h1>{t['author']}</h1><p class="lead">{t['profile_intro']}</p></section>
<section class="reading-copy">
<h2>{t['origin_title']}</h2><p>{t['origin_text']}</p>
<div class="link-row">{link(product, 'Ledglet')}{link(product + '#releases', t['releases'])}</div>
<h2>{t['process_title']}</h2><p>{t['process_text']}</p>
<div class="link-row">{link(STORY, t['story_link'])}{link(DEV, 'DEV')}{link(GITHUB, 'GitHub')}</div>
<h2>{t['contact']}</h2><p>{t['profile_contact']}</p><div class="link-row">{link(support, t['contact_support'])}</div>
</section>'''
    if page == 'product':
        screens = ''.join(
            f'<li><figure><img src="/assets/screens/{file}.webp" width="540" height="1200" loading="lazy" decoding="async" alt="{escape(t[key + "_alt"], quote=True)}"><figcaption>{t[key]}</figcaption></figure></li>'
            for file, key in PRODUCT_SCREENS
        )
        answers = (
            f'<details><summary>{escape(t["beta_question"])}</summary>'
            f'<p>{escape(t["beta_help"])}</p><p>{link(BETA, t["access_cta"])}</p></details>'
        )
        answers += ''.join(
            product_answer(question, answer)
            for question, answer in [*t['questions'], (t['comparison_title'], t['comparison_text'])]
        )
        gallery = f'<section class="screens" aria-labelledby="screens-title"><p class="eyebrow">{t["screens_label"]}</p><h2 id="screens-title">{t["screens_title"]}</h2><p class="section-lead">{t["screens_note"]}</p><ul class="screen-strip" tabindex="0" aria-labelledby="screens-title">{screens}</ul></section>'
        body = f'''<section class="product-hero" id="app"><div><p class="eyebrow">{t['product_tag']}</p><h1>Ledglet</h1>{badge}<p class="lead">{t['product_pitch']}</p><p>{t['product_detail']}</p><div class="actions">{link(STORE, t['install_cta'] + ' <span aria-hidden="true">→</span>', 'button')}</div></div><div class="product-art large" aria-hidden="true">{mark}<span>Ledglet</span><div class="art-rules"><i></i><i></i><i></i></div></div></section>
{gallery}
<section class="feature-list"><h2>{t['features_title']}</h2>{product_features(lang, t)}</section>
<section class="offer"><p class="eyebrow">FREE / PRO</p><h2 id="plans">{t['offer_title']}</h2><p class="section-lead">{t['offer_intro']}</p>{feature_table(t)}<div class="preview-note"><h3>{t['preview_title']}</h3><p>{t['preview_text']}</p></div><p class="small muted">{t['price_note']}</p></section>
<section class="about"><div><h2>{t['access_title']}</h2><p>{t['access_text']}</p><div class="link-row">{link(STORE, t['install_cta'])}{link('#releases', t['releases'])}</div><p>{t['setup_text']}</p><p>{t['backup_note']}</p><p>{link(support, t['contact_support'])}. {t['feedback_note']}</p></div><div><p class="eyebrow">{t['reading']}</p><p>{t['legal_intro']}</p>{legal_links}</div></section>
<section class="about faq"><h2>{t['faq_title']}</h2><div>{answers}</div></section>
<section class="about" id="releases"><h2>{t['releases']}</h2>
<article id="build-29"><p class="eyebrow"><time datetime="2026-12">{t['release_date']}</time> · {t['beta']}</p>
<h3>Ledglet 0.1.27 · {t['build_label']} 29</h3>
<ul><li>{t['backup_change']}</li><li>{t['category_change']}</li></ul>
<div class="link-row">{link(STORE, t['store_link'])}{link(ALTERNATIVETO, t['directory_link'])}</div></article></section>
<section class="about story"><img src="/assets/software-factory.webp" width="1935" height="813" loading="lazy" decoding="async" alt=""><div><h2>{t['story_title']}</h2><p>{t['story_text']}</p><div class="link-row">{link(STORY, t['story_link'])}{link(profile, t['profile_link'])}</div></div></section>'''
        return t['product_page_title'], body
    if page == 'support':
        return t['support_title'], f'''<section class="page-intro"><p class="eyebrow">INWESTMAN / LEDGLET</p>
<h1>{t['support_title']}</h1><p class="lead">{t['support_intro']}</p>
{link('mailto:support@inwestman.uk', 'support@inwestman.uk', 'email-link')}</section>
<section class="reading-copy">
<p>{t['support_promise']}</p>
<h2>{t['support_report']}</h2><p>{t['support_guidance']}</p>
<h2>{t['support_private']}</h2><p>{t['support_safety']}</p>
{link(route(lang,'website_privacy'), t['website_privacy'], 'text-link')}
</section>'''
    if page == 'website_privacy':
        return t['web_page_title'], f'<section class="page-intro"><p class="eyebrow">INWESTMAN</p><h1>{t["web_title"]}</h1></section><article class="reading-copy"><p>{t["web_text"]}</p><p>{link("https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement", t["hosting_privacy"])}</p><p>{t["web_email"]}</p><p>{t["web_product"]}</p>{link(privacy,t["privacy"],"text-link")}</article>'
    if page == 'history':
        title = t['history']
        privacy_is_draft = privacy_approval(config)[0] == 'draft'
        current = t['current_draft'] if privacy_is_draft else t['current_version']
        changes = t['draft_changes'] if privacy_is_draft else t['release_changes']
        archive_links = ''.join(
            f'<li>{link(route(lang, archive_page), t[label], "text-link")}</li>'
            for archive_page, label in (
                ('preview_privacy', 'preview_privacy_link'),
                ('lock_privacy', 'lock_privacy_link'),
                ('reviewer_privacy', 'reviewer_privacy_link'),
                ('country_privacy', 'country_privacy_link'),
                ('previous_privacy', 'previous_privacy_link'),
                ('archive', 'archive_link'),
            )
        )
        body = f'<section class="page-intro"><p class="eyebrow">LEDGLET</p><h1>{title}</h1><p class="lead">{t["history_intro"]}</p></section><section class="reading-copy"><h2>{current}</h2><p>{changes}</p>{legal_links}<h2>{t["archive_title"]}</h2><p>{t["archive_text"]}</p><ul>{archive_links}</ul></section>'
        return t['history_title'], body
    if page in ARCHIVED_PRIVACY:
        content = (source / f'content/archive/{ARCHIVED_PRIVACY[page]}/{lang}/privacy.html').read_text()
        heading = re.search(r'<h1>(.*?)</h1>', content, re.S)
        title = heading.group(1) if heading else t['privacy_title']
        if heading:
            content = content[:heading.start()] + content[heading.end():]
        note = t['archived'] if page == 'archive' else t['previous_privacy_archived']
        intro = f'<p class="archive-note">{note}</p>'
    else:
        content = (source / f'content/{lang}/{page}.html').read_text()
        title = t[page + '_title']
        intro = ''
    return title, f'<section class="page-intro legal-intro"><p class="eyebrow">LEDGLET / INWESTMAN</p><h1>{title}</h1>{intro}<!--LEGAL_METADATA--></section>' + legal_article(content, t['contents'])


def render(source, lang, page, config, translations):
    t = translations[lang]
    title, body = page_body(source, lang, page, translations, config)
    if page in GUIDES:
        article = t['articles'][page]
        description = article['summary']
        html_title = article.get('html_title', title)
    else:
        html_title = title
        key = {'product': 'product_pitch', 'support': 'support_intro', 'profile': 'profile_intro',
               'guides': 'guides_description', 'not_found': 'missing_text', 'home': 'page_description',
               'privacy': 'privacy_description', 'terms': 'terms_description',
               'history': 'history_description', 'website_privacy': 'web_description'}.get(page, 'archive_text')
        description = t[key]
    origin = config['origin']
    discovery = discovery_metadata(origin, lang, page, title, description, translations)
    status, effective = (
        privacy_approval(config) if page in CURRENT_PRIVACY_PAGES
        else (config['legal_status'], config['effective_date'])
    )
    is_draft = config['legal_status'] == 'draft' or status == 'draft'
    archive_version = ARCHIVED_PRIVACY.get(page)
    version = config['legal_version']
    if archive_version:
        status = 'archived'
        version = archive_version
        effective = archive_version.split('.', 1)[0]
    elif page == 'privacy':
        version = config.get('privacy_version', version)
    effective = effective or t['not_effective']
    meta = f'<dl class="legal-meta" data-legal-status="{status}"><div><dt>{t["version"]}</dt><dd>{version}</dd></div><div><dt>{t["effective"]}</dt><dd>{effective}</dd></div></dl>'
    body = body.replace('<!--LEGAL_METADATA-->', meta)
    addresses = '' if page == 'not_found' else f'<link rel="canonical" href="{origin + route(lang,page)}">' + ''.join(f'<link rel="alternate" hreflang="{other}" href="{origin + route(other,page)}">' for other in config['languages'])
    languages = ''.join(f'<a href="{route(other,page)}" lang="{other}" hreflang="{other}" aria-label="{translations[other]["lang_name"]}"'+(' aria-current="page"' if other == lang and page != 'not_found' else '')+f'><span class="lang-full">{translations[other]["lang_name"]}</span><span class="lang-short">{translations[other]["lang_name"][:3].upper()}</span></a>' for other in config['languages'])
    legal_page = page in ('privacy', 'terms', 'history') or archive_version is not None
    def nav_item(target, label):
        if page == target:
            return f'<span aria-current="page">{label}</span>'
        current = ' aria-current="true"' if target == 'product' and legal_page else ''
        return f'<a href="{route(lang,target)}"{current}>{label}</a>'
    navigation = (nav_item('product', t['products']) + nav_item('guides', t['guides'])
                  + nav_item('support', t['support']))
    banner = f'<div class="draft-banner" role="status">{t["draft"]}</div>' if is_draft else ''
    robots = 'noindex, nofollow' if is_draft or archive_version or page == 'not_found' else 'index, follow'
    return f'''<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{escape(html_title)}</title><meta name="description" content="{escape(description, quote=True)}"><meta name="robots" content="{robots}"><meta name="color-scheme" content="light dark">{addresses}{discovery}<link rel="stylesheet" href="/assets/site.css"><link rel="icon" href="/assets/favicon.svg" type="image/svg+xml"></head>
<body><a class="skip" href="#main">{t['skip']}</a>{banner}<header class="site-header"><a class="wordmark" href="{route(lang,'home')}" aria-label="InWestMan · {t['home']}">InWestMan<span class="brand-dot">.</span></a><nav aria-label="{t['menu']}">{navigation}</nav><nav class="languages" aria-label="{t['language']}">{languages}</nav></header>
<main id="main" class="site-main">{body}</main><footer class="site-footer"><div><a class="wordmark" href="{route(lang,'home')}">InWestMan<span class="brand-dot">.</span></a><p>{t['footer_text']}</p><p class="small">© {t['operator']}</p></div><div class="footer-links">{link(route(lang,'support'),t['support'])}{link(route(lang,'privacy'),t['privacy'])}{link(route(lang,'terms'),t['terms'])}{link(route(lang,'history'),t['history'])}{link(route(lang,'website_privacy'),t['website_privacy'])}{link(GITHUB,'GitHub →')}</div></footer></body></html>\n'''


def prepare_output(source, output, *, ignore_assets=None):
    source, output = Path(source).resolve(), Path(output).resolve()
    if output == source or source.is_relative_to(output):
        raise ValueError('Output must not contain the source tree')
    if output.exists() and not (output / '.inwestman-generated').is_file():
        raise ValueError('Output exists without the generator ownership marker')
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)
    (output / '.inwestman-generated').write_text('Generated output; edit content sources.\n')
    shutil.copytree(source / 'assets', output / 'assets', ignore=ignore_assets)
    return output


def build_site(source, output, publish=False):
    source = Path(source).resolve()
    config, translations = metadata(source, publish)
    for lang in config['languages']:
        for label in sorted(GUIDE_LABELS):
            require_guide_text(lang, translations[lang].get(label), label)
        translations[lang]['articles'] = read_guides(source, lang)
    favicon = (source / 'favicon.ico').read_bytes()
    output = prepare_output(source, output)
    (output / 'favicon.ico').write_bytes(favicon)
    for lang in config['languages']:
        for page in ROUTES:
            destination = output / route(lang,page).lstrip('/') / 'index.html'
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(render(source,lang,page,config,translations))
    (output / '404.html').write_text(render(source, 'en', 'not_found', config, translations))
    (output / '.nojekyll').touch()
    (output / 'CNAME').write_text('inwestman.uk\n')
    (output / 'robots.txt').write_text('User-agent: *\n' + ('Disallow: /\n' if config['legal_status'] == 'draft' else 'Allow: /\nSitemap: https://inwestman.uk/sitemap.xml\n'))
    excluded = set(ARCHIVED_PRIVACY)
    if privacy_approval(config)[0] == 'draft':
        excluded.update(CURRENT_PRIVACY_PAGES)
    urls = ''.join(f'<url><loc>{config["origin"] + route(lang,page)}</loc></url>' for lang in config['languages'] for page in ROUTES if page not in excluded)
    (output / 'sitemap.xml').write_text(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n')
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('dist'))
    parser.add_argument('--publish', action='store_true', help='Require creator-approved legal metadata')
    args = parser.parse_args()
    try:
        result = build_site(Path(__file__).resolve().parents[1], args.output, args.publish)
    except ValueError as error:
        parser.exit(2, f'{error}\n')
    print(f'Built {len(ROUTES) * 3} pages in {result}')
