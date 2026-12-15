"""Alcance: tablas exactas de Windsor por periodo (el alcance no es sumable entre periodos)."""
import datetime as dt
from ingest import REG_MAP, OTRAS, n

D = dt.date.fromisoformat
iso = lambda d: d.isoformat()
add = lambda s, k: iso(D(s) + dt.timedelta(days=k))


def week_start(s):                       # semanas domingo-sábado, como Meta
    d = D(s)
    return iso(d - dt.timedelta(days=(d.weekday() + 1) % 7))


def month_end(s):
    d = D(s[:7] + '-01')
    nxt = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return iso(nxt - dt.timedelta(days=1))


def windows(y):
    """Ventanas predefinidas del dashboard, a partir del último día cargado y."""
    ms = y[:7] + '-01'
    pme = add(ms, -1)
    return {'w30': (add(y, -29), y), 'w14': (add(y, -13), y), 'mtd': (ms, y),
            'pm': (pme[:7] + '-01', pme), 'year': (y[:4] + '-01-01', y)}


def norm_region(name, known):
    name = REG_MAP.get(name, name)
    if name.endswith(' District'):
        name = name[:-9]
    return name if name in known else OTRAS


class ReachBuilder:
    """Pide a Windsor el alcance y lo convierte al formato de DATA.RT / R7 / reach / RB."""

    def __init__(self, store, client, log):
        self.s, self.c, self.log = store, client, log

    def camp_reach(self, d1, d2):
        """{campaign_id: reach} en el rango."""
        out = {}
        for r in self.c.get(['campaign_id', 'reach', 'impressions'], d1, d2):
            if r['campaign_id'] in self.s.cidx and n(r.get('reach')) > 0:
                out[r['campaign_id']] = int(n(r['reach']))
        return out

    # ---- series RT (día / semana / mes) ----
    def series(self, d1, y):
        rt = {'d': [], 'w': [], 'm': []}
        for r in self.c.get(['date', 'campaign_id', 'reach', 'impressions'], d1, y):
            c = self.s.cidx.get(r['campaign_id'])
            if c is not None and n(r.get('reach')) > 0:
                rt['d'].append([c, r['date'], int(r['reach'])])
        ws = week_start(d1)
        while ws <= y:
            lo, hi = max(ws, '2026-01-01'), min(add(ws, 6), y)
            for cid, v in self.camp_reach(lo, hi).items():
                rt['w'].append([self.s.cidx[cid], ws, v])
            ws = add(ws, 7)
        m = d1[:7]
        while m + '-01' <= y:
            lo, hi = m + '-01', min(month_end(m + '-01'), y)
            for cid, v in self.camp_reach(lo, hi).items():
                rt['m'].append([self.s.cidx[cid], m, v])
            m = add(month_end(m + '-01'), 1)[:7]
        return rt

    # ---- ventanas: campaña / adset / anuncio ----
    def levels(self, d1, d2):
        out = {}
        for lvl, idf in (('campaign', 'campaign_id'), ('adset', 'adset_id'), ('ad', 'ad_id')):
            rows = self.c.get([idf, 'reach', 'frequency', 'impressions'], d1, d2)
            known = {'campaign': self.s.cidx, 'adset': self.s.sidx, 'ad': self.s.aidx}[lvl]
            out[lvl] = sorted([[r[idf], int(n(r['reach'])), round(n(r.get('frequency')), 4)]
                               for r in rows if r.get(idf) in known and n(r.get('reach')) > 0])
        return out

    # ---- desgloses ----
    def breakdowns(self, d1, d2):
        known = {self.s.d['dims'][r[2]] for r in self.s.d['B']['reg']} | {OTRAS}
        spec = {'plat': ['publisher_platform'], 'pos': ['publisher_platform', 'platform_position'],
                'age': ['age'], 'gen': ['gender'], 'reg': ['region']}
        out = {}
        for bk, dims in spec.items():
            acc = {}
            for r in self.c.get(['campaign_id'] + dims + ['reach', 'impressions'], d1, d2):
                c = self.s.cidx.get(r['campaign_id'])
                if c is None or n(r.get('reach')) < 20:
                    continue
                key = '|'.join(str(r[x]) for x in dims)
                if bk == 'reg':
                    key = norm_region(key, known)
                a = acc.setdefault((c, key), [0, 0])
                a[0] += int(n(r['reach'])); a[1] += int(n(r.get('impressions')))
            out[bk] = sorted([[c, k, v[0], v[1]] for (c, k), v in acc.items()])
        return out
