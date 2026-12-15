"""Cliente mínimo de la API REST de Windsor.ai (connectors.windsor.ai)."""
import json, os, time, urllib.parse, urllib.request, urllib.error

BASE = 'https://connectors.windsor.ai/'


class WindsorError(RuntimeError):
    pass


class Windsor:
    def __init__(self, api_key, connector='facebook', account=None, timeout=600, retries=4):
        if not api_key:
            raise WindsorError('Falta WINDSOR_API_KEY')
        self.key, self.conn, self.acc = api_key, connector, account
        self.timeout, self.retries = timeout, retries
        self.calls = 0

    def get(self, fields, date_from, date_to):
        params = {'api_key': self.key, 'fields': ','.join(fields), 'date_from': date_from, 'date_to': date_to}
        if self.acc:
            params['select_accounts'] = self.acc
        url = BASE + self.conn + '?' + urllib.parse.urlencode(params, safe=',')
        last = None
        for i in range(self.retries):
            try:
                self.calls += 1
                with urllib.request.urlopen(url, timeout=self.timeout) as r:
                    body = r.read().decode('utf-8')
                d = json.loads(body)
                rows = d.get('data') if isinstance(d, dict) else d
                if rows is None:
                    raise WindsorError('Respuesta sin "data": %s' % body[:300].replace(self.key, '***'))
                return rows
            except urllib.error.HTTPError as e:
                msg = e.read().decode('utf-8', 'replace')[:300].replace(self.key, '***')
                last = WindsorError('HTTP %s: %s' % (e.code, msg))
                if e.code in (400, 401, 403, 404):     # no se arregla reintentando
                    break
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, WindsorError) as e:
                last = WindsorError(str(e).replace(self.key, '***'))
            time.sleep(5 * (2 ** i))
        raise last
