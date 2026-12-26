# -*- coding: utf-8 -*-
"""한국어 페이지 → en/, ja/ 페이지 만들기.

  python _i18n/build.py extract   번역이 필요한(한글이 든) 문장을 뽑아 _i18n/missing-<lang>.json 에 적음
  python _i18n/build.py build     _i18n/en.json, ja.json 으로 en/, ja/ 페이지를 만듦 (빠진 문장이 있으면 멈춤)

번역 단위: 블록 태그 사이의 글(굵게·링크 같은 인라인 태그 포함)과 alt/title/aria-label/meta 설명.
한글이 없는 글은 그대로 둠. 한국어 페이지를 고친 뒤 extract → 번역 채우기 → build.
"""
import html, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.join(ROOT, '_i18n')
PAGES = ['index.html', 'download.html', 'manual.html', 'release-notes.html', 'privacy.html', 'license.html']
LANGS = {'en': ('en', 'en_US'), 'ja': ('ja', 'ja_JP')}
SITE = 'https://www.wakestride.com/'
INLINE = {'strong', 'b', 'em', 'i', 'a', 'code', 'br', 'span', 'kbd', 'small', 'sup', 'sub', 'mark', 'u', 's'}
ATTRS = ('alt', 'title', 'aria-label', 'placeholder', 'data-ko')
META = re.compile(r'<meta\s+(?:name|property)="(?:description|og:title|og:description|og:image:alt|twitter:title|twitter:description)"\s+content="([^"]*)"')
HANGUL = re.compile('[가-힣]')
TOKEN = re.compile(r'<!--.*?-->|<script\b.*?</script>|<style\b.*?</style>|<[^>]+>|[^<]+', re.S)


def tag_name(t):
    m = re.match(r'</?\s*([a-zA-Z0-9]+)', t)
    return m.group(1).lower() if m else None


def runs(src):
    """(start, end) 범위: 블록 경계 사이의 글 덩어리(인라인 태그 포함), 앞뒤 공백 제외."""
    out, cur = [], None
    for m in TOKEN.finditer(src):
        t = m.group(0)
        if t.startswith('<'):
            n = tag_name(t)
            if not t.startswith('<!--') and n in INLINE and cur is not None:
                cur[1] = m.end()
                continue
            if not t.startswith('<!--') and n in INLINE and cur is None and n != 'br':
                cur = [m.start(), m.end()]
                continue
            if cur:
                out.append(tuple(cur))
            cur = None
        else:
            if cur is None:
                cur = [m.start(), m.end()]
            else:
                cur[1] = m.end()
    if cur:
        out.append(tuple(cur))
    res = []
    for a, b in out:
        seg = src[a:b]
        lead = len(seg) - len(seg.lstrip())
        trail = len(seg) - len(seg.rstrip())
        a2, b2 = a + lead, b - trail
        # 덩어리 끝에 붙은 여는 인라인 태그/앞의 닫는 태그만 있는 경우 등은 그대로 둬도 키가 같으면 괜찮음
        if a2 < b2 and HANGUL.search(re.sub(r'<[^>]+>', '', src[a2:b2])):
            res.append((a2, b2))
    return res


def attrs(src):
    res = []
    for m in re.finditer(r'<[a-zA-Z][^>]*>', src):
        t = m.group(0)
        if t.startswith('<script') or t.startswith('<style'):
            continue
        for a in ATTRS:
            for am in re.finditer(r'\s%s="([^"]*)"' % re.escape(a), t):
                if HANGUL.search(am.group(1)):
                    res.append((m.start() + am.start(1), m.start() + am.end(1)))
        mm = META.match(t)
        if mm and HANGUL.search(mm.group(1)):
            res.append((m.start() + mm.start(1), m.start() + mm.end(1)))
    return res


def norm(s):
    return re.sub(r'\s+', ' ', s).strip()


def spans(src):
    # 같은 범위가 겹치지 않게(attrs는 태그 안, runs는 태그 밖이라 겹치지 않음). 언어 바꾸기 칸은 번역하지 않음
    skip = [(m.start(), m.end()) for m in re.finditer(r'<nav class="lang-switch".*?</nav>', src, re.S)]
    return sorted(x for x in set(runs(src) + attrs(src)) if not any(a <= x[0] < b for a, b in skip))


def load(lang):
    # _i18n/<lang>/*.json 을 모두 합침(페이지별로 나눠 둠). 같은 문장은 한 번만 적으면 됨.
    d = {}
    folder = os.path.join(HERE, lang)
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if name.endswith('.json') and not name.startswith('_'):
            d.update(json.load(open(os.path.join(folder, name), encoding='utf-8')))
    return d


def raw(lang):
    # 글 단위로 못 잡는 것(스크립트 안 예문 등): [[원문, 번역], ...] 을 그대로 바꿔 끼움
    p = os.path.join(HERE, lang, '_raw.json')
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else []


def extract():
    keys, where = [], {}
    for page in PAGES:
        src = open(os.path.join(ROOT, page), encoding='utf-8').read()
        for a, b in spans(src):
            k = norm(src[a:b])
            if k not in where:
                keys.append(k)
                where[k] = page
    for lang in LANGS:
        have = load(lang)
        miss = {}
        for k in keys:
            if k not in have:
                miss.setdefault(where[k], {})[k] = ''
        p = os.path.join(HERE, 'missing-' + lang + '.json')
        if miss:
            json.dump(miss, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        elif os.path.exists(p):
            os.remove(p)
        unused = [k for k in have if k not in where]
        print(f'{lang}: 전체 {len(keys)}, 빠짐 {sum(len(v) for v in miss.values())}, 안 쓰는 번역 {len(unused)}')


def lang_switch(page, lang):
    def href(l):
        if l == lang:
            return None
        if l == 'ko':
            return ('../' if lang != 'ko' else '') + page
        return (l + '/' if lang == 'ko' else '../' + l + '/') + page
    items = []
    for l, label in (('ko', '한국어'), ('en', 'English'), ('ja', '日本語')):
        h = href(l)
        text = f'<span class="ls-full">{label}</span><span class="ls-short">{l.upper()}</span>'  # 좁은 화면은 KO/EN/JA
        items.append(f'<a href="{h}" hreflang="{l}" lang="{l}" title="{label}">{text}</a>' if h
                     else f'<span class="ls-on" aria-current="true" lang="{l}">{text}</span>')
    return '<nav class="lang-switch" aria-label="Language">' + ''.join(items) + '</nav>'


SWITCH_CSS = ('<style>.lang-switch{display:flex;gap:.35rem;flex-wrap:wrap;margin-top:1.2rem;font-size:.78rem}'
              '.lang-switch a,.lang-switch .ls-on{padding:.2rem .5rem;border-radius:999px;border:1px solid rgba(255,255,255,.14);'
              'color:inherit;opacity:.7;text-decoration:none;white-space:nowrap}'
              '.lang-switch .ls-on{opacity:1;border-color:currentColor}.lang-switch a:hover{opacity:1}'
              '.lang-switch .ls-short{display:none}'
              '.header-inner .lang-switch{margin:0 .9rem 0 auto}'
              '@media (max-width:760px){.lang-switch{margin-top:0;margin-left:auto;font-size:.68rem;flex-wrap:nowrap;gap:.2rem;flex-shrink:0}'
              '.lang-switch a,.lang-switch .ls-on{padding:.15rem .4rem}.lang-switch .ls-full{display:none}.lang-switch .ls-short{display:inline}'
              '.header-inner .lang-switch{margin-right:.5rem}}'
              '@media (max-width:560px){.sidebar{flex-wrap:wrap;row-gap:.35rem}.sidebar .lang-switch{order:9;width:100%;justify-content:flex-end}}</style>')


def url_of(page, lang):
    p = '' if page == 'index.html' else page
    return SITE + ('' if lang == 'ko' else lang + '/') + p


def head_links(page):
    out = [f'<link rel="alternate" hreflang="{l}" href="{url_of(page, l)}" />' for l in ('ko', 'en', 'ja')]
    out.append(f'<link rel="alternate" hreflang="x-default" href="{url_of(page, "ko")}" />')
    return '\n'.join(out)


def decorate(src, page, lang):
    """언어 바꾸기 + hreflang. 이미 있으면 바꿔 끼움(한국어 원본에도 씀)."""
    # 몇 번을 돌려도 같은 결과가 나오게, 넣었던 것과 그 앞뒤 공백을 지우고 같은 모양으로 다시 넣음
    src = re.sub(r'\s*<link rel="alternate" hreflang[^\n]*', '', src)
    src = re.sub(r'\s*<style>\.lang-switch.*?</style>', '', src, flags=re.S)
    src = re.sub(r'\s*<nav class="lang-switch".*?</nav>\s*', '\n', src, flags=re.S)
    src = src.replace('</head>', '\n' + head_links(page) + '\n' + SWITCH_CSS + '\n</head>', 1)
    i = src.find('</aside>')
    if i < 0:
        i = src.find('<a class="back-link"')  # 개인정보·약관: 머리줄의 돌아가기 링크 앞
    if i < 0:
        raise SystemExit(f'{page}: 언어 바꾸기를 넣을 곳이 없음')
    return src[:i] + '  ' + lang_switch(page, lang) + '\n  ' + src[i:]


def build():
    data = {l: load(l) for l in LANGS}
    bad = 0
    for page in PAGES:
        path = os.path.join(ROOT, page)
        src = open(path, encoding='utf-8', newline='').read()
        ko = decorate(src, page, 'ko')
        if ko != src:
            open(path, 'w', encoding='utf-8', newline='').write(ko)
        src = ko
        for lang, (code, locale) in LANGS.items():
            tr = data[lang]
            out, last = [], 0
            for a, b in spans(src):
                k = norm(src[a:b])
                v = tr.get(k, '')
                if not v:
                    bad += 1
                    print(f'빠짐 [{lang}] {page}: {k[:60]}')
                    v = src[a:b]
                out.append(src[last:a]); out.append(v); last = b
            out.append(src[last:])
            s = ''.join(out)
            s = s.replace('<html lang="ko">', f'<html lang="{code}">', 1)
            if lang == 'ja':  # 한국어 글꼴(맑은 고딕)로 가나가 넓게 보여서 일본어 글꼴을 앞에
                s = s.replace('</head>', "<style>:root{--font:-apple-system,BlinkMacSystemFont,'Hiragino Sans','Hiragino Kaku Gothic ProN','Yu Gothic UI','Meiryo','Segoe UI',sans-serif}</style>\n</head>", 1)
            s = s.replace('content="ko_KR"', f'content="{locale}"')
            s = re.sub(r'(<link rel="canonical" href=")[^"]*', lambda m: m.group(1) + url_of(page, lang), s)
            s = re.sub(r'(<meta property="og:url" content=")[^"]*', lambda m: m.group(1) + url_of(page, lang), s)
            s = re.sub(r'((?:src|href)=")(images/|downloads/)', r'\1../\2', s)
            # 번역하지 않는 페이지(예: release-notes-beta.html)는 한국어 원본으로
            s = re.sub(r'(href=")([a-z0-9-]+\.html)', lambda m: m.group(1) + (m.group(2) if m.group(2) in PAGES else '../' + m.group(2)), s)
            for old, new in raw(lang):
                if old not in s and page == 'index.html':
                    print(f'raw 못 찾음 [{lang}]: {old[:50]}'); bad += 1
                s = s.replace(old, new)
            s = re.sub(r'<nav class="lang-switch".*?</nav>', lang_switch(page, lang), s, flags=re.S)
            os.makedirs(os.path.join(ROOT, lang), exist_ok=True)
            open(os.path.join(ROOT, lang, page), 'w', encoding='utf-8', newline='').write(s)
    if bad:
        print(f'빠진 번역 {bad}개 — 한국어 그대로 들어감')
        sys.exit(1)
    print('완료')


if __name__ == '__main__':
    {'extract': extract, 'build': build}.get(sys.argv[1] if len(sys.argv) > 1 else '', lambda: print(__doc__))()
