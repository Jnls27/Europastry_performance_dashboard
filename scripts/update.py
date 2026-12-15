"""Actualización diaria del dashboard Europastry Meta Ads.

Uso: python scripts/update.py            (en GitHub Actions, con WINDSOR_API_KEY)
Hace: pide a Windsor los últimos días (con margen para atribución tardía y días perdidos),
      recalcula el alcance, valida, y regenera index.html. Si algo no cuadra, NO escribe nada.
"""
import base64, datetime as dt, json, os, sys, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from ingest import Store, off, BASE, n
from reach import ReachBuilder, windows, add, week_start, month_end

ROOT = Path(__file__).resolve().parent.parent
ACCOUNT = os.environ.get('WINDSOR_ACCOUNT', '1680756098729501')
MARGIN = 7                                    # días que se vuelven a pedir cada noche

COMMON = ['spend', 'impressions', 'link_clicks']
POSF = COMMON + ['actions_lead', 'instagram_profile_visits', 'instagram_profile_follow', 'actions_post_engagement',
                 'actions_post_reaction', 'actions_comment', 'actions_post', 'actions_onsite_conversion_post_save',
                 'video_thruplay_watched_actions_video_view']
ENT = ['campaign_id', 'campaign', 'campaign_objective', 'adset_id', 'adset_name', 'ad_id', 'ad_name']
F = {
    'ads': ['date', 'account_id'] + ENT + COMMON + ['actions_lead', 'instagram_profile_visits', 'instagram_profile_follow'],
    'v3': ['date', 'ad_id', 'actions_video_view', 'video_thruplay_watched_actions_video_view', 'impressions'],
    'eng': ['date', 'account_id'] + ENT + COMMON + ['instagram_profile_visits', 'instagram_profile_follow', 'actions_video_view',
            'video_thruplay_watched_actions_video_view', 'actions_post_engagement', 'actions_post_reaction',
            'actions_comment', 'actions_post', 'actions_onsite_conversion_post_save'],
    'meta': ['account_id'] + ENT + ['effective_status', 'adset_effective_status', 'campaign_effective_status',
                                    'thumbnail_url', 'ad_preview_shareable_link'],
    'pos': ['date', 'campaign_id', 'publisher_platform', 'platform_position'] + POSF,
    'ag': ['date', 'campaign_id', 'age', 'gender'] + POSF,
    'reg': ['date', 'campaign_id', 'region'] + COMMON + ['actions_onsite_conversion_lead_grouped', 'instagram_profile_follow',
            'actions_post_engagement', 'actions_post_reaction', 'actions_comment', 'actions_post',
            'actions_onsite_conversion_post_save', 'video_thruplay_watched_actions_video_view'],
}


def daterange(a, b):
    d, out = a, []
    while d <= b:
        out.append(d); d = add(d, 1)
    return out


def own(rows, account):
    """Filtra por cuenta cuando la fila trae account_id."""
    if not account:
        return rows
    acc = str(account).replace('act_', '')
    return [r for r in rows if 'account_id' not in r or r['account_id'] is None
            or str(r['account_id']).replace('act_', '') == acc]


def fetch_thumb(url):
    try:
        raw = urllib.request.urlopen(url, timeout=30).read()
        try:
            from PIL import Image
            import io
            im = Image.open(io.BytesIO(raw)).convert('RGB'); im.thumbnail((120, 120))
            buf = io.BytesIO(); im.save(buf, 'JPEG', quality=70); raw = buf.getvalue()
        except Exception:
            if len(raw) > 30000:
                return ''
        return 'data:image/jpeg;base64,' + base64.b64encode(raw).decode()
    except Exception:
        return ''


def validate(old, new, start, y, log):
    errs = []
    keys = [(r[0], r[1]) for r in new['D']]
    if len(keys) != len(set(keys)):
        errs.append('D tiene filas duplicadas (día, anuncio)')
    if len(new['D']) < 0.98 * len(old['D']):
        errs.append('D pierde filas: %d -> %d' % (len(old['D']), len(new['D'])))
    # D frente a B.pos por día (misma fuente, distinta consulta)
    dsum, bsum = {}, {}
    for r in new['D']:
        if start <= r[0] <= y: dsum[r[0]] = dsum.get(r[0], 0) + r[3]
    base = BASE
    for r in new['B']['pos']:
        day = (base + dt.timedelta(days=r[0])).isoformat()
        if start <= day <= y: bsum[day] = bsum.get(day, 0) + (r[5] if len(r) > 5 else 0)
    for day in daterange(start, y):
        a, b = dsum.get(day, 0), bsum.get(day, 0)
        if max(a, b) and abs(a - b) > 0.03 * max(a, b):
            errs.append('Impresiones de %s no cuadran: anuncios %d vs ubicaciones %d' % (day, a, b))
    camps_active = any(c['st'] == 'ACTIVE' for c in new['camps'])
    if camps_active and y not in dsum:
        errs.append('No hay datos de %s (ayer) y hay campañas activas: Windsor aún no los tiene' % y)
    # alcance <= impresiones
    for w, blk in new['RB'].items():
        for bk, rows in blk.items():
            for r in rows:
                if r[2] > r[3] * 1.001 + 2:
                    errs.append('RB %s/%s alcance>impresiones: %s' % (w, bk, r)); break
    return errs


def main(today=None, client=None, root=ROOT, write=True):
    log = []
    if not today:
        today = os.environ.get('TODAY')
    if not today:
        try:
            from zoneinfo import ZoneInfo
            today = dt.datetime.now(ZoneInfo('Europe/Madrid')).date().isoformat()
        except Exception:
            today = dt.datetime.now(dt.timezone(dt.timedelta(hours=1))).date().isoformat()
    y = add(today, -1)
    data = json.load(open(root / 'dash_data.json', encoding='utf-8'))
    old = json.loads(json.dumps(data))
    if client is None:
        from windsor import Windsor
        client = Windsor(os.environ.get('WINDSOR_API_KEY'), account=ACCOUNT)
    S = Store(data)
    last = data['updated']
    start = max(min(add(last, 1), add(y, -(MARGIN - 1))), '2026-01-01')
    start = min(start, y)
    log.append('Hoy %s · ayer %s · último día cargado %s · se piden %s → %s' % (today, y, last, start, y))
    dates = set(daterange(start, y))

    ads, eng = own(client.get(F['ads'], start, y), ACCOUNT), own(client.get(F['eng'], start, y), ACCOUNT)
    meta = own(client.get(F['meta'], start, y), ACCOUNT)
    v3 = client.get(F['v3'], start, y)
    pos, ag, reg = client.get(F['pos'], start, y), client.get(F['ag'], start, y), client.get(F['reg'], start, y)
    S.ensure_entities(meta + ads + eng)

    # --- D y B: se sustituyen los días pedidos ---
    data['D'] = [r for r in data['D'] if r[0] not in dates] + S.build_D(ads, v3, eng, dates)
    data['D'].sort(key=lambda r: (r[0], r[1]))
    o1, o2 = off(start), off(y)
    newB = S.build_B(pos, ag, reg, dates)
    for k in ('pos', 'ag', 'reg'):
        data['B'][k] = [r for r in data['B'][k] if not (o1 <= r[0] <= o2)] + newB[k]
        data['B'][k].sort(key=lambda r: (r[0], r[1], r[2], r[3]))

    # --- alcance ---
    R = ReachBuilder(S, client, log)
    rt = R.series(start, y)
    ws0, m0 = week_start(start), start[:7]
    data['RT']['d'] = [x for x in data['RT']['d'] if x[1] not in dates] + rt['d']
    data['RT']['w'] = [x for x in data['RT']['w'] if x[1] < ws0] + rt['w']
    data['RT']['m'] = [x for x in data['RT']['m'] if x[1] < m0] + rt['m']
    for k in ('d', 'w', 'm'):
        data['RT'][k].sort(key=lambda x: (x[1], x[0]))
    cur, prv = R.camp_reach(add(y, -6), y), R.camp_reach(add(y, -13), add(y, -7))
    data['R7'] = {'cur': cur, 'prv': prv}
    W = windows(y)
    pm_key = W['pm'][0][:7]
    meta_blk = data.setdefault('meta', {})
    for name, (a, b) in W.items():
        if name == 'pm' and meta_blk.get('pm') == pm_key and 'pm' in data['reach']:
            continue                                   # mes pasado ya calculado
        data['reach'][name] = R.levels(a, b)
        data['RB'][name] = R.breakdowns(a, b)
    meta_blk['pm'] = pm_key

    # --- miniaturas de anuncios nuevos ---
    for a in data['ads']:
        u = a.pop('thumb_url', None)
        if u and not a.get('img'):
            a['img'] = fetch_thumb(u)

    data['updated'] = y
    data['updatedAt'] = dt.datetime.now().strftime('%d/%m/%Y %H:%M')
    try:
        from zoneinfo import ZoneInfo
        data['updatedAt'] = dt.datetime.now(ZoneInfo('Europe/Madrid')).strftime('%d/%m/%Y %H:%M')
    except Exception:
        pass
    errs = validate(old, data, start, y, log)
    for l in S.log + log:
        print(l)
    if errs:
        print('\nVALIDACIÓN FALLIDA, no se escribe nada:')
        for e in errs: print(' -', e)
        return 1, data
    if write:
        (root / 'dash_data.json').write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        tpl = (root / 'template.html').read_text(encoding='utf-8')
        (root / 'index.html').write_text(tpl.replace('__DATA__', json.dumps(data, ensure_ascii=False, separators=(',', ':'))), encoding='utf-8')
    print('OK: datos hasta %s (%d llamadas a Windsor)' % (y, getattr(client, 'calls', 0)))
    return 0, data


if __name__ == '__main__':
    sys.exit(main()[0])
