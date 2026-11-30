#!/usr/bin/env python3
"""Поиск ошибок и противоречий в карточках (дополняет validate.py).
Запуск: python3 scripts/lint_cards.py [--net]   (--net — проверить внешние ссылки на фото)
"""
import json, re, sys, os, datetime, collections, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TODAY = datetime.date.today().isoformat()
YEAR = int(TODAY[:4])
CUR_BY_COUNTRY = {'RU': 'RUB', 'US': 'USD', 'GB': 'GBP', 'CA': 'CAD', 'AU': 'AUD', 'NZ': 'NZD', 'DE': 'EUR', 'FR': 'EUR',
                  'IT': 'EUR', 'NL': 'EUR', 'CH': 'CHF', 'CZ': 'CZK', 'KR': 'KRW', 'JP': 'JPY', 'CN': 'CNY', 'HK': 'HKD',
                  'SG': 'SGD', 'IN': 'INR', 'MX': 'MXN', 'CL': 'CLP', 'AR': 'ARS', 'BR': 'BRL', 'EG': 'EGP', 'IL': 'ILS',
                  'TR': 'TRY', 'ZA': 'ZAR', 'KE': 'KES', 'ID': 'IDR', 'MY': 'MYR', 'SA': 'SAR', 'QA': 'QAR', 'DK': 'DKK',
                  'SE': 'SEK'}
NET = '--net' in sys.argv
LAT = re.compile(r'[A-Za-z]'); CYR = re.compile(r'[А-Яа-яЁё]')
SKIP_KEYS = {'url', 'website', 'admissions_url', 'intl_students_url', 'source_url', 'file', 'id', 'name', 'en', 'local',
             'short', 'alt', 'author', 'license', 'currency', 'period', 'kind', 'level', 'field', 'language', 'exam',
             'type', 'city_size', 'ownership', 'confidence', 'art', 'accessed', 'verified_at', 'start', 'end', 'source',
             'min_score', 'title', 'country', 'coverage'}

def strings(o, path=''):
    if isinstance(o, str): yield path, o
    elif isinstance(o, dict):
        for k, v in o.items():
            if k in SKIP_KEYS: continue
            yield from strings(v, f'{path}.{k}')
    elif isinstance(o, list):
        for i, v in enumerate(o): yield from strings(v, f'{path}[{i}]')

def money(m):
    return (m or {}).get('amount'), (m or {}).get('currency'), (m or {}).get('period')

def per_year(m):
    a, c, p = money(m)
    if a is None: return None
    return a * {'year': 1, 'semester': 2, 'month': 12, 'week': 52, 'total': None}.get(p, 1) if p != 'total' else None

def check(f, r):
    E = []
    add = lambda kind, msg: E.append((kind, msg))
    cid = r['id']; ru = r['country'] == 'RU'
    # --- фото
    ph = r.get('photos') or []
    if not ph: add('фото', 'нет ни одного фото')
    seen = set()
    for i, p in enumerate(ph, 1):
        fl = p.get('file', '')
        if fl.startswith('http'):
            add('фото', f'фото {i} подгружается с чужого сайта (хотлинк): {fl[:70]}')
            if NET:
                code = subprocess.run(['curl', '-s', '-o', '/dev/null', '-w', '%{http_code}', '-m', '20', '-A', 'Mozilla/5.0', '-L', fl], capture_output=True, text=True).stdout
                if code != '200': add('фото', f'фото {i} не открывается (HTTP {code})')
        else:
            pp = ROOT / 'data' / fl
            if not pp.exists(): add('фото', f'фото {i}: файл {fl} не найден')
            elif pp.stat().st_size < 15000: add('фото', f'фото {i}: подозрительно маленький файл ({pp.stat().st_size} б)')
        if fl in seen: add('фото', f'фото {i} — дубль')
        seen.add(fl)
        if not p.get('caption'): add('фото', f'фото {i} без подписи')
        elif LAT.search(p['caption']) and not CYR.search(p['caption']): add('язык', f'подпись фото {i} не по-русски: {p["caption"][:50]}')
    if ph and not ph[0].get('file', '').startswith('http'):
        pass
    # лишние файлы в папке
    d = ROOT / 'data' / 'photos' / cid
    if d.exists():
        used = {Path(p.get('file', '')).name for p in ph if not p.get('file', '').startswith('http')}
        for x in d.iterdir():
            if x.name not in used: add('фото', f'файл {x.name} в папке не используется в карточке')
    # --- деньги
    c = r.get('cost') or {}
    mn, mx = per_year(c.get('tuition_min')), per_year(c.get('tuition_max'))
    if mn is not None and mx is not None and money(c.get('tuition_min'))[1] == money(c.get('tuition_max'))[1] and mn > mx:
        add('цены', f'tuition_min ({mn}/год) больше tuition_max ({mx}/год)')
    exp = CUR_BY_COUNTRY.get(r['country'])
    for path, m in [('cost.tuition_min', c.get('tuition_min')), ('cost.tuition_max', c.get('tuition_max'))] + \
                   [(f'programs[{i}].tuition', p.get('tuition')) for i, p in enumerate(r.get('programs') or [])]:
        a, cur, per = money(m)
        if a is None: continue
        if a < 0: add('цены', f'{path}: отрицательная сумма')
        if ru and cur and cur != 'RUB': add('цены', f'{path}: валюта {cur} у российского вуза')
        if per == 'month' and 'tuition' in path: add('цены', f'{path}: плата за обучение указана в месяц — проверить')
        if cur == 'RUB' and per == 'year' and 0 < a < 10000: add('цены', f'{path}: {a} ₽ в год — подозрительно мало')
    # программы вне диапазона min/max
    if mn is not None and mx is not None:
        cur0 = money(c.get('tuition_min'))[1]
        for i, p in enumerate(r.get('programs') or []):
            t = p.get('tuition'); py = per_year(t)
            if py is None or money(t)[1] != cur0: continue
            if py < mn * 0.98 or py > mx * 1.02: add('цены', f'программа «{p["name"][:40]}»: {py:,.0f}/год вне диапазона cost {mn:,.0f}–{mx:,.0f}')
    if money(c.get('tuition_max'))[0] == 0 and not ru: pass
    if money(c.get('tuition_max'))[0] == 0: add('цены', 'tuition_max = 0 — максимальная цена не может быть нулём')
    for k in ('tuition_min', 'tuition_max'):
        n = (c.get(k) or {}).get('note', '')
        if re.search(r'^(итог|полный бюджет)', n.strip(), re.I): add('цены', f'{k}: в цену обучения записан полный бюджет — проверить')
    lm = c.get('living_month_estimate')
    if lm and money(lm)[2] not in ('month', None): add('цены', 'living_month_estimate указан не в месяц')
    dm = (r.get('dorm') or {}).get('cost_month')
    if dm and money(dm)[2] not in ('month', None): add('цены', 'dorm.cost_month указан не в месяц')
    if r.get('dorm', {}) and r['dorm'].get('available') is False and dm: add('логика', 'общежития нет (available=false), но указана цена')
    # --- проходные баллы
    for i, p in enumerate(r.get('programs') or []):
        ps = p.get('passing_score') or {}
        if ps.get('value') is not None and ps.get('year') and ps['year'] > YEAR and ps.get('kind') in ('ege_total','ege_avg','score'):
            add('баллы', f'«{p["name"][:40]}»: проходной балл с годом {ps["year"]} — это будущий год')
        if ps.get('kind') == 'ege_total' and ps.get('value') and not (100 <= ps['value'] <= 410):
            add('баллы', f'«{p["name"][:40]}»: сумма ЕГЭ {ps["value"]} вне разумного диапазона')
        if ps.get('kind') == 'gpa_certificate' and ps.get('value') and ru and not (2 <= ps['value'] <= 5):
            add('баллы', f'«{p["name"][:40]}»: средний балл аттестата {ps["value"]} вне 2–5')
        if not ru and p.get('budget_places'): add('логика', f'«{p["name"][:40]}»: бюджетные места у зарубежного вуза')
        if p.get('duration_years') and not (1 <= p['duration_years'] <= 8): add('логика', f'«{p["name"][:40]}»: срок {p["duration_years"]} лет')
    # --- ЕГЭ минимумы
    for s, v in ((r.get('requirements') or {}).get('ege_min_per_subject') or {}).items():
        if not (20 <= v <= 100): add('баллы', f'минимум ЕГЭ {s}: {v}')
    # --- сроки
    for d in r.get('deadlines') or []:
        e = d.get('end') or d.get('start') or ''
        if len(e) == 10 and e < TODAY: add('сроки', f'срок в прошлом: «{d["what"][:60]}» ({e})')
        if d.get('start') and d.get('end') and len(d['start']) == len(d['end']) == 10 and d['start'] > d['end']:
            add('сроки', f'начало позже конца: «{d["what"][:50]}»')
        for k in ('start', 'end'):
            v = d.get(k)
            if v and not re.fullmatch(r'(\d{4}-)?\d{2}-\d{2}', v): add('сроки', f'неверный формат даты {v}')
    if not r.get('deadlines'): add('сроки', 'нет ни одного срока')
    # --- рейтинги
    for rk in r.get('rankings') or []:
        if rk.get('year') and rk['year'] < YEAR - 1: add('рейтинг', f'{rk["name"]} {rk["year"]} — устаревший год')
    # --- виза
    if ru and (r.get('visa') or {}).get('needed_for_ru'): add('логика', 'у российского вуза заполнена виза')
    if not ru and not (r.get('visa') or {}).get('notes'): add('виза', 'нет описания визы для россиян')
    # --- даты учёта
    if r.get('founded') and not (1000 <= r['founded'] <= YEAR): add('логика', f'founded={r["founded"]}')
    if (r.get('data_year') or 0) < YEAR - 1: add('учёт', f'data_year={r.get("data_year")}')
    for s in r.get('sources') or []:
        if s.get('accessed', '') > TODAY: add('учёт', f'источник с датой из будущего: {s["accessed"]}')
        if 'каталог прототипа' in s.get('covers', ''): add('учёт', 'источник из каталога прототипа (не перепроверен)')
    if r.get('confidence') == 'high' and len(r.get('todo') or []) >= 4: add('учёт', f'confidence=high при {len(r["todo"])} пунктах todo')
    # --- текст
    for path, s in strings(r):
        if re.search(r'\bNone\b|\bnull\b|TODO|lorem|\?\?\?|xxx', s): add('текст', f'{path}: служебное слово в тексте: {s[:60]}')
        if '  ' in s: add('текст', f'{path}: двойной пробел')
        l, cy = len(LAT.findall(s)), len(CYR.findall(s))
        if len(s) > 40 and l > 0.6 * (l + cy) and not path.startswith('.programs') and 'grants' not in path:
            add('язык', f'{path}: текст не переведён: {s[:60]}')
        if s.count('«') != s.count('»'): add('текст', f'{path}: непарные кавычки «»')
        if s.count('(') != s.count(')'): add('текст', f'{path}: непарные скобки')
    if len(r.get('summary', '')) < 150: add('текст', 'короткое summary')
    return E

def main():
    allE = {}
    for f in sorted((ROOT / 'data/institutions').rglob('*.json')):
        r = json.loads(f.read_text())
        e = check(f, r)
        if e: allE[r['id']] = e
    cnt = collections.Counter(k for e in allE.values() for k, _ in e)
    for cid, e in allE.items():
        print(f'## {cid} ({len(e)})')
        for k, m in e: print(f'   [{k}] {m}')
    print('\nИтого по типам:', dict(cnt.most_common()))
    print('Карточек с замечаниями:', len(allE))

if __name__ == '__main__':
    main()
