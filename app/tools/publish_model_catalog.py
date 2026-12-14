"""Publish only public chat model IDs. Run outside the web root on the website host."""
import datetime as dt
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import tempfile

HOSTS = {'openai': 'api.openai.com', 'agnes': 'apihub.agnes-ai.com'}
PUBLIC_NAMES = {
    'openai': re.compile(r'(?:gpt-\d+(?:\.\d+)?o?(?:-(?:astra|sol|terra|luna|mini|nano))?'
                         r'|o[134](?:-mini)?)(?:-\d{4}-\d{2}-\d{2})?'),
    'agnes': re.compile(r'agnes-\d+(?:\.\d+)?-(?:flash|pro)(?:-(?:alpha|beta|theta))?'),
}
SITE_CATALOG = Path('/volume1/sweety.tw/sweety-models.json')


def fetch_models(provider, key):
    # Keep requests on the chosen HTTPS host. Do not follow redirects with credentials.
    bundle = Path('/etc/ssl/certs/ca-certificates.crt')
    context = ssl.create_default_context(cafile=str(bundle) if bundle.is_file() else None)
    conn = http.client.HTTPSConnection(HOSTS[provider], timeout=15, context=context)
    try:
        conn.request('GET', '/v1/models', headers={
            'Authorization': 'Bearer ' + key, 'Accept': 'application/json',
            'User-Agent': 'Sweety-Model-Catalog/1',
        })
        response = conn.getresponse()
        if response.status != 200:
            raise ConnectionError('HTTP %d' % response.status)
        return json.loads(response.read(2_000_000))['data']
    finally:
        conn.close()


def order(name):
    # Version components are numbers. Keep the undated aliases ahead of snapshots.
    family, major, minor = re.match(r'(gpt-|agnes-|o)(\d+)(?:\.(\d+))?', name).groups()
    dated = bool(re.search(r'-\d{4}-\d{2}-\d{2}$', name))
    return dated, family == 'o', -int(major), -int(minor or 0), name


def public_models(provider, rows):
    if not isinstance(rows, list):
        return []
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    result = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = row.get('id')
        if not isinstance(name, str) or len(name) > 96 or not PUBLIC_NAMES[provider].fullmatch(name):
            continue
        if row.get('shutdown_date') and str(row['shutdown_date'])[:10] <= today:
            continue
        types = row.get('supported_endpoint_types')
        if types and 'openai' not in types:
            continue
        result.add(name)
    return sorted(result, key=order)


def previous_catalog(path):
    try:
        doc = json.loads(path.read_bytes())
        if doc['version'] != 1:
            return {}
        valid = {}
        for provider in HOSTS:
            entry = doc['providers'].get(provider, {})
            ids = entry.get('models')
            stamp = entry.get('updatedAt')
            if (isinstance(stamp, str) and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', stamp)
                    and isinstance(ids, list) and ids
                    and all(isinstance(m, str) and PUBLIC_NAMES[provider].fullmatch(m) for m in ids)):
                valid[provider] = {'models': ids, 'updatedAt': stamp}
        return valid
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {}


def publish(path, keys, fetch=fetch_models):
    previous = previous_catalog(path)
    providers = dict(previous)
    failed = False
    for provider in HOSTS:
        try:
            models = public_models(provider, fetch(provider, keys[provider]))
            if not models:
                raise ValueError('no chat models')
            providers[provider] = {
                'models': models,
                'updatedAt': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            }
            print(provider, len(models), 'models')
        except Exception as exc:
            # Upstream responses and exception strings can contain private information.
            failed = True
            print(provider, 'refresh failed:', type(exc).__name__)
    if set(providers) != set(HOSTS):
        return 1
    if providers != previous:
        text = json.dumps({'version': 1, 'providers': providers}, indent=2) + '\n'
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix='.sweety-models-', suffix='.tmp')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                stream.write(text)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(tmp, 0o644)
            os.replace(tmp, path)
        finally:
            Path(tmp).unlink(missing_ok=True)
    return int(failed)


if __name__ == '__main__':
    credentials = Path(__file__).resolve().with_name('credentials.json')
    if credentials.stat().st_mode & 0o077:
        raise SystemExit('Use a private credentials file')
    raise SystemExit(publish(SITE_CATALOG, json.loads(credentials.read_bytes())))
