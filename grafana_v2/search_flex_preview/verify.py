"""Exercise the dashboard's production PromQL against the running preview."""

import json
import math
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).parent
DASHBOARD = json.loads((ROOT / '../dashboards/grafana_v9-11/search/RediSearchFlex.json').read_text())
ORIGINAL = json.loads((ROOT / '../dashboards/grafana_v9-11/search/RediSearchQPS.json').read_text())
assert DASHBOARD['panels'][:len(ORIGINAL['panels'])] == ORIGINAL['panels']
assert {k: v for k, v in DASHBOARD.items() if k not in ('panels', 'title', 'uid')} == {k: v for k, v in ORIGINAL.items() if k not in ('panels', 'title', 'uid')}
assert [p['title'] for p in DASHBOARD['panels'][len(ORIGINAL['panels']):] if p['type'] == 'row'] == ['Flex']
print('Original dashboard preserved exactly; one Flex row appended.', flush=True)
FIXTURES = json.loads((ROOT / 'fixtures.json').read_text())


def request(url, data=None):
    body = None if data is None else json.dumps(data).encode()
    with urlopen(Request(url, data=body, headers={'Content-Type': 'application/json'}), timeout=10) as response:
        return json.load(response)


def panels(items):
    for item in items:
        yield item
        yield from panels(item.get('panels', []))


PANELS = {panel['title']: panel for panel in panels(DASHBOARD['panels'][len(ORIGINAL['panels']):])}


def query(expr, cluster='flex-dmc-demo', db='42', interval='1m'):
    expr = expr.replace('$__rate_interval', interval).replace('$cluster', cluster).replace('$db', db)
    result = request('http://localhost:19090/api/v1/query?' + urlencode({'query': expr}))
    assert result['status'] == 'success', result
    return result['data']['result']


def target(title, number=0):
    return PANELS[title]['targets'][number]['expr']


def equals(expr, expected, **scope):
    result = query(expr, **scope)
    if expected is None:
        return not result
    return len(result) == 1 and math.isclose(float(result[0]['value'][1]), expected, rel_tol=1e-6, abs_tol=1e-6)


def eventually(expr, expected, **scope):
    end = time.monotonic() + 35
    while time.monotonic() < end:
        if equals(expr, expected, **scope):
            return
        time.sleep(1)
    raise AssertionError((expr, expected, query(expr, **scope)))


configuration = request('http://localhost:18080/api/state')
initial = configuration['settings']
defaults = configuration['defaults']


def change(**updates):
    settings = dict(defaults, **updates)
    request('http://localhost:18080/api/state', settings)
    return settings


try:
    change(preset='populated')
    eventually(target('Index RAM over time'), FIXTURES['populated']['metrics']['search_indexes_ram_bytes'] * 4.6)
    for cluster, db in [('flex-dmc-demo', '42'), ('flex-neptune-demo', 'demo-search'), ('.*', 'standalone-search')]:
        for panel in PANELS.values():
            for item in panel.get('targets', []):
                result = query(item['expr'], cluster=cluster, db=db)
                assert result, (cluster, panel['title'], item['refId'])
                assert all(math.isfinite(float(point['value'][1])) for point in result), panel['title']
        assert equals('max(redis_server_search_number_of_indexes{cluster=~"$cluster",db=~"$db"})', 6, cluster=cluster, db=db)
        assert equals(target('Index RAM over time'), FIXTURES['populated']['metrics']['search_indexes_ram_bytes'] * 4.6, cluster=cluster, db=db)
        shard_points = query(target('Index RAM over time', 1), cluster=cluster, db=db)
        assert {point['metric']['redis'] for point in shard_points} == {'1', '2', '3'}
    print('All panel queries run with DMC, Neptune and unlabelled-cluster fixtures.', flush=True)

    for preset in ('none', 'empty', 'multiple', 'no_text', 'dropped', 'populated'):
        change(preset=preset)
        fixture = FIXTURES[preset]
        eventually(target('Index RAM over time'), fixture['metrics']['search_indexes_ram_bytes'] * 4.6)
        assert equals('max(redis_server_search_number_of_indexes{cluster=~"$cluster",db=~"$db"})', fixture['index_count']), preset
        assert equals(target('Shared disk cache usage'), fixture['metrics']['search_disk_cache_usage_bytes'] * 4.6), preset
        if preset == 'no_text':
            assert equals(target('TEXT RAM'), 0)
            assert equals(target('TEXT SST storage'), 0)
        print('Lifecycle:', preset, flush=True)

    for omission in (True, False):
        change(preset='populated', omit_zeros=omission,
               overrides={'search_disk_text_inverted_index_memtable_bytes': 0})
        eventually(target('TEXT RAM', 1), 0)
    change(preset='populated', overrides={'search_disk_text_inverted_index_memtable_bytes': None})
    eventually(target('TEXT RAM', 1), 0)
    print('Omitted, explicit and missing resource zeros render as zero on healthy shards.', flush=True)

    change(preset='populated', failed_shards=['2'])
    eventually(target('Index RAM over time'), FIXTURES['populated']['metrics']['search_indexes_ram_bytes'] * 3)
    change(preset='populated', failed_shards=['1', '2', '3'])
    eventually(target('Index RAM over time'), None)
    assert equals('max(redis_server_search_number_of_indexes{cluster=~"$cluster",db=~"$db"})', None)
    change(scrape_failure=True)
    eventually('up{job="search-flex-preview"}', 0)
    assert equals(target('Index RAM over time'), None)
    print('Redis and exporter failures stay unavailable rather than becoming zero.', flush=True)

finally:
    request('http://localhost:18080/api/state', initial)

print('Preview query verification passed.', flush=True)
