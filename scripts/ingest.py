"""Conversión de filas de Windsor.ai al formato del dashboard (DATA)."""
import json, datetime as dt
BASE = dt.date(2026, 1, 1)           # origen de los desplazamientos de día en B
LEGACY = {'23854251728620194', '120205861899190195'}   # campañas excluidas
REG_MAP = {'Andalusia': 'Andalucía', 'Balearic Islands': 'Islas Baleares',
           'Principality of Asturias': 'Asturias', 'Region of Murcia': 'Murcia',
           'Unknown': 'Desconocida'}
OTRAS = 'Otras (fuera de ES/PT)'
ENG_TYPES = ('alcance', 'engagement')
n = lambda x: x or 0


def load_rows(path):
    """Lee un resultado de Windsor (JSON, con o sin texto previo) y devuelve la lista de filas."""
    t = open(path, encoding='utf-8').read()
    i = min([x for x in (t.find('{'), t.find('[')) if x >= 0])
    d = json.loads(t[i:])
    return d['data'] if isinstance(d, dict) else d


def off(s):
    return (dt.date.fromisoformat(s) - BASE).days


def camp_type(objective, name):
    o = (objective or '').upper()
    if 'VISITAS_PERFIL' in (name or '').upper():
        return 'trafico'
    return {'OUTCOME_LEADS': 'leads', 'OUTCOME_AWARENESS': 'alcance', 'OUTCOME_ENGAGEMENT': 'engagement'}.get(o)


def status_camp(s):
    return 'ACTIVE' if s == 'ACTIVE' else 'PAUSED'


class Store:
    def __init__(self, data):
        self.d = data
        self.cidx = {c['id']: i for i, c in enumerate(data['camps'])}
        self.aidx = {a['id']: i for i, a in enumerate(data['ads'])}
        self.sidx = {s['id']: i for i, s in enumerate(data['adsets'])}
        self.didx = {v: i for i, v in enumerate(data['dims'])}
        self.log = []

    def dim(self, v):
        if v not in self.didx:
            self.didx[v] = len(self.d['dims']); self.d['dims'].append(v)
        return self.didx[v]

    # ---------- entidades ----------
    def ensure_entities(self, rows):
        """Añade campañas / adsets / anuncios nuevos y actualiza nombres y estados."""
        for r in rows:
            cid = r.get('campaign_id')
            if not cid or cid in LEGACY:
                continue
            if cid not in self.cidx:
                t = camp_type(r.get('campaign_objective'), r.get('campaign'))
                if t is None:
                    self.log.append('Campaña ignorada por objetivo no soportado: %s %s' % (cid, r.get('campaign_objective')))
                    continue
                self.cidx[cid] = len(self.d['camps'])
                self.d['camps'].append({'id': cid, 'name': r.get('campaign'), 'type': t, 'st': 'ACTIVE'})
                self.log.append('NUEVA campaña %s (%s) tipo %s' % (cid, r.get('campaign'), t))
            c = self.d['camps'][self.cidx[cid]]
            if r.get('campaign_effective_status'):
                c['st'] = status_camp(r['campaign_effective_status'])
            sid = r.get('adset_id')
            if sid:
                if sid not in self.sidx:
                    self.sidx[sid] = len(self.d['adsets'])
                    self.d['adsets'].append({'id': sid, 'name': r.get('adset_name'), 'c': cid, 'st': 'ACTIVE'})
                    self.log.append('NUEVO adset %s (%s)' % (sid, r.get('adset_name')))
                if r.get('adset_effective_status'):
                    self.d['adsets'][self.sidx[sid]]['st'] = status_camp(r['adset_effective_status'])
            aid = r.get('ad_id')
            if aid:
                if aid not in self.aidx:
                    self.aidx[aid] = len(self.d['ads'])
                    self.d['ads'].append({'id': aid, 'name': r.get('ad_name'), 's': sid, 'c': cid, 'st': 'ACTIVE', 'prev': '', 'img': ''})
                    self.log.append('NUEVO anuncio %s (%s)' % (aid, r.get('ad_name')))
                a = self.d['ads'][self.aidx[aid]]
                if r.get('effective_status'):
                    a['st'] = r['effective_status']
                if r.get('ad_preview_shareable_link'):
                    a['prev'] = r['ad_preview_shareable_link']
                if r.get('thumbnail_url'):
                    a['thumb_url'] = r['thumbnail_url']   # se descarga aparte (ver update.py)

    # ---------- filas diarias por anuncio (D) ----------
    def build_D(self, ads, v3, eng, dates):
        A = {(r['date'], r['ad_id']): r for r in ads if r['date'] in dates}
        V = {(r['date'], r['ad_id']): r for r in v3 if r['date'] in dates}
        E = {(r['date'], r['ad_id']): r for r in eng if r['date'] in dates}
        out = []
        for (day, aid) in A.keys() | E.keys():
            if aid not in self.aidx:
                continue
            ad = self.d['ads'][self.aidx[aid]]
            ct = self.d['camps'][self.cidx[ad['c']]]['type']
            a, e, v = A.get((day, aid), {}), E.get((day, aid), {}), V.get((day, aid), {})
            src = a or e
            row = [src.get('spend'), src.get('impressions'), src.get('link_clicks'), a.get('actions_lead'),
                   src.get('instagram_profile_visits'), src.get('instagram_profile_follow'),
                   v.get('actions_video_view', e.get('actions_video_view')),
                   src.get('video_thruplay_watched_actions_video_view')]
            if ct in ENG_TYPES:
                row += [e.get(k) for k in ('actions_post_engagement', 'actions_post_reaction', 'actions_comment',
                                           'actions_post', 'actions_onsite_conversion_post_save')]
            else:
                row += [0] * 5
            row = [round(n(x), 2) if i == 0 else int(round(n(x))) for i, x in enumerate(row)]
            out.append([day, self.aidx[aid]] + row)
        out.sort(key=lambda r: (r[0], r[1]))
        return out

    # ---------- desgloses (B) ----------
    def _brow(self, r, k1, k2, lead_key, with_pv):
        c = self.cidx.get(r['campaign_id'])
        if c is None:
            return None
        v = [round(n(r.get('spend')), 2), int(round(n(r.get('impressions')))), int(round(n(r.get('link_clicks')))),
             int(round(n(r.get(lead_key)))),
             int(round(n(r.get('instagram_profile_visits')))) if with_pv else 0,
             int(round(n(r.get('instagram_profile_follow')))),
             int(round(n(r.get('actions_post_engagement')))), int(round(n(r.get('actions_post_reaction')))),
             int(round(n(r.get('actions_comment')))), int(round(n(r.get('actions_post')))),
             int(round(n(r.get('actions_onsite_conversion_post_save')))),
             int(round(n(r.get('video_thruplay_watched_actions_video_view'))))]
        row = [off(r['date']), c, k1, k2] + v
        while len(row) > 5 and row[-1] == 0:
            row.pop()
        return row

    def build_B(self, pos, ag, reg, dates):
        out = {'pos': [], 'ag': [], 'reg': []}
        for r in pos:
            if r['date'] in dates:
                x = self._brow(r, self.dim(r['publisher_platform']), self.dim(r['platform_position']), 'actions_lead', True)
                if x: out['pos'].append(x)
        for r in ag:
            if r['date'] in dates:
                x = self._brow(r, self.dim(r['age']), self.dim(r['gender']), 'actions_lead', True)
                if x: out['ag'].append(x)
        acc = {}
        known = {self.d['dims'][i] for i in {row[2] for row in self.d['B']['reg']}}
        for r in reg:
            if r['date'] not in dates:
                continue
            name = REG_MAP.get(r['region'], r['region'])
            if name.endswith(' District'):
                name = name[:-9]
            if name not in known:
                name = OTRAS
            key = (r['date'], r['campaign_id'], name)
            if key in acc:
                for k in ('spend', 'impressions', 'link_clicks', 'actions_onsite_conversion_lead_grouped',
                          'instagram_profile_follow', 'actions_post_engagement', 'actions_post_reaction',
                          'actions_comment', 'actions_post', 'actions_onsite_conversion_post_save',
                          'video_thruplay_watched_actions_video_view'):
                    acc[key][k] = n(acc[key].get(k)) + n(r.get(k))
            else:
                acc[key] = dict(r, region=name)
        for (day, cid, name), r in acc.items():
            x = self._brow(r, self.dim(name), self.dim(''), 'actions_onsite_conversion_lead_grouped', False)
            if x: out['reg'].append(x)
        for k in out:
            out[k].sort(key=lambda r: (r[0], r[1], r[2], r[3]))
        return out
