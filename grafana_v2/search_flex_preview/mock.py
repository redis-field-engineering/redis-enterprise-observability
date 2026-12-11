"""Controllable Prometheus fixtures for the Search on Flex dashboard preview."""

import copy
import json
import math
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).parent
FIXTURES = json.loads((ROOT / 'fixtures.json').read_text())
DEFAULT = {
    'preset': 'populated',
    'memory_multiplier': 1,
    'omit_zeros': True,
    'failed_shards': [],
    'scrape_failure': False,
    'qps': 80,
    'latency_ms': 3,
    'total_cursors': 5,
    'idle_cursors': 2,
    'indexing_failures': 3,
    'gc_cycles': 40,
    'gc_duration_ms': 240,
    'gc_bytes': 1200000,
    'overrides': {},
}
STATE = copy.deepcopy(DEFAULT)
LOCK = threading.Lock()
COUNTERS = {'processed': 0, 'commands': 0, 'execution_ms': 0}
UPDATED = time.time()


def advance_counters():
    global UPDATED
    now = time.time()
    elapsed = now - UPDATED
    COUNTERS['processed'] += elapsed * STATE['qps']
    COUNTERS['commands'] += elapsed * STATE['qps'] / 2
    COUNTERS['execution_ms'] += elapsed * STATE['qps'] * STATE['latency_ms']
    UPDATED = now


def labels(values):
    return ','.join(f'{key}={json.dumps(str(value))}' for key, value in values.items())


def samples(platform, state, counters):
    """Emit each platform's labels, including Neptune health without a role."""
    fixture = FIXTURES[state['preset']]
    dbs = ['42', '84'] if platform == 'dmc' else ['demo-search', 'empty-search']
    if platform == 'unlabelled':
        dbs = ['standalone-search', 'standalone-empty']
    for db_index, db in enumerate(dbs):
        for shard, role, factor in [('1', 'master', 1), ('2', 'master', 1.6), ('3', 'slave', 2)]:
            if db_index and shard != '1':
                continue
            base = {'db': db}
            if platform == 'dmc':
                base['redis'] = shard
            else:
                base.update(db_id=str(42 + db_index), shard_id=shard)
            info_labels = dict(base, role=role)
            health_labels = info_labels if platform == 'dmc' else base
            healthy = shard not in state['failed_shards']
            yield 'up', health_labels, int(healthy), 'gauge'
            if not healthy:
                continue
            count = 0 if db_index else fixture['index_count']
            yield 'search_number_of_indexes', info_labels, count, 'gauge'
            yield 'search_number_of_active_indexes', info_labels, count, 'gauge'
            yield 'search_number_of_active_indexes_running_queries', info_labels, min(count, 2), 'gauge'
            yield 'search_number_of_active_indexes_indexing', info_labels, min(count, 1), 'gauge'
            yield 'search_total_indexing_time', info_labels, count * 1000 * factor, 'gauge'
            resources = {name: 0 if db_index else value * state['memory_multiplier'] * factor
                         for name, value in fixture['metrics'].items()}
            if not db_index:
                resources.update(state['overrides'])
            for name, value in resources.items():
                if value is not None and (value > 0 or not state['omit_zeros']):
                    yield name, info_labels, value, 'gauge'
            for name, source in [('search_used_memory_indexes', 'search_indexes_ram_bytes'),
                                 ('search_largest_memory_index', 'search_largest_index_ram_bytes')]:
                yield name, info_labels, resources[source], 'gauge'
            # Search suppresses the other INFO sections when no indexes exist.
            if not count:
                continue
            for field, amount in fixture['fields'].items():
                title = field.title()
                yield f'search_fields_{field}_{title}', info_labels, amount, 'gauge'
                if amount:
                    yield f'search_fields_{field}_IndexErrors', info_labels, state['indexing_failures'] if field == 'text' else 0, 'gauge'
                    yield f'search_fields_{field}_Sortable', info_labels, 1 if field != 'vector' else 0, 'gauge'
                    yield f'search_fields_{field}_NoIndex', info_labels, 0, 'gauge'
            yield 'search_fields_tag_CaseSensitive', info_labels, min(1, fixture['fields'].get('tag', 0)), 'gauge'
            yield 'search_fields_vector_HNSW', info_labels, fixture['fields'].get('vector', 0), 'gauge'
            yield 'search_fields_vector_Flat', info_labels, 0, 'gauge'
            for name, value in [('total_queries_processed', counters['processed']),
                                ('total_query_commands', counters['commands']),
                                ('total_query_execution_time_ms', counters['execution_ms'])]:
                yield 'search_' + name, info_labels, value * factor, 'counter'
            yield 'search_total_active_queries', info_labels, 2 if state['qps'] else 0, 'gauge'
            for kind in ('total', 'idle'):
                yield f'search_global_{kind}_user', info_labels, state[f'{kind}_cursors'], 'gauge'
                yield f'search_global_{kind}_internal', info_labels, 1 if kind == 'total' else 0, 'gauge'
                yield f'search_global_{kind}', info_labels, state[f'{kind}_cursors'] + (1 if kind == 'total' else 0), 'gauge'
            for name, value in [
                ('errors_indexing_failures', state['indexing_failures']),
                ('errors_for_index_with_max_failures', state['indexing_failures']),
                ('gc_bytes_collected', state['gc_bytes'] * factor),
                ('gc_total_cycles', state['gc_cycles']),
                ('gc_total_ms_run', state['gc_duration_ms'] * factor),
                ('gc_total_docs_not_collected', 12), ('gc_marked_deleted_vectors', 4),
            ]:
                yield 'search_' + name, info_labels, value, 'gauge'
                legacy = {'gc_bytes_collected': 'bytes_collected', 'gc_total_cycles': 'total_cycles',
                          'gc_total_ms_run': 'total_ms_run', 'gc_total_docs_not_collected': 'total_docs_not_collected_by_gc',
                          'gc_marked_deleted_vectors': 'marked_deleted_vectors'}.get(name)
                if legacy:
                    yield 'search_' + legacy, info_labels, value, 'gauge'


def exposition(platform, state, counters, timestamp=None):
    lines, seen = [], set()
    for name, label_values, value, kind in samples(platform, state, counters):
        name = 'redis_server_' + name
        if name not in seen:
            lines.append(f'# TYPE {name} {kind}')
            seen.add(name)
        suffix = '' if timestamp is None else f' {timestamp}'
        lines.append(f'{name}{{{labels(label_values)}}} {value}{suffix}')
    return '\n'.join(lines) + '\n'


def validate(value):
    if not isinstance(value, dict) or set(value) != set(DEFAULT):
        raise ValueError('Keep the settings keys shown in the editor.')
    if value['preset'] not in FIXTURES:
        raise ValueError('Unknown preset.')
    for key in ('memory_multiplier', 'qps', 'latency_ms', 'total_cursors', 'idle_cursors',
                'indexing_failures', 'gc_cycles', 'gc_duration_ms'):
        if not isinstance(value[key], (int, float)) or not math.isfinite(value[key]) or value[key] < 0:
            raise ValueError(f'{key} must be a finite nonnegative number.')
    if not isinstance(value['gc_bytes'], (int, float)) or not math.isfinite(value['gc_bytes']):
        raise ValueError('gc_bytes must be finite; signed adjustments are allowed.')
    if not isinstance(value['omit_zeros'], bool) or not isinstance(value['scrape_failure'], bool):
        raise ValueError('omit_zeros and scrape_failure must be booleans.')
    if not isinstance(value['failed_shards'], list) or not set(value['failed_shards']) <= {'1', '2', '3'}:
        raise ValueError('failed_shards must contain shard strings 1, 2 or 3.')
    if not isinstance(value['overrides'], dict) or not set(value['overrides']) <= set(FIXTURES['populated']['metrics']):
        raise ValueError('overrides keys must be resource metric names without redis_server_.')
    for name, number in value['overrides'].items():
        if number is not None and (not isinstance(number, (int, float)) or not math.isfinite(number) or number < 0):
            raise ValueError(f'{name} must be nonnegative or null to omit it.')
    return value


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, content_type='application/json', status=200):
        body = body.encode()
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == '/':
            return self.reply((ROOT / 'index.html').read_text(), 'text/html; charset=utf-8')
        with LOCK:
            if self.path == '/api/state':
                return self.reply(json.dumps({'settings': STATE, 'defaults': DEFAULT, 'presets': {key: value['description'] for key, value in FIXTURES.items()},
                                              'metrics': list(FIXTURES['populated']['metrics'])}))
            platform = self.path.removeprefix('/metrics/')
            if platform not in ('dmc', 'neptune', 'unlabelled'):
                return self.reply('Not found', 'text/plain', 404)
            if STATE['scrape_failure']:
                return self.reply('Simulated scrape failure', 'text/plain', 503)
            advance_counters()
            self.reply(exposition(platform, STATE, COUNTERS), 'text/plain; version=0.0.4')

    def do_POST(self):
        if self.path != '/api/state':
            return self.reply('Not found', 'text/plain', 404)
        try:
            value = validate(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            with LOCK:
                advance_counters()
                STATE.update(value)
            self.reply(json.dumps({'ok': True}))
        except (ValueError, KeyError, TypeError) as error:
            self.reply(json.dumps({'error': str(error)}), status=400)

    def log_message(self, *_):
        pass


def seed(path):
    """Backfill an empty TSDB before starting Prometheus, avoiding head overlap."""
    end = int(time.time() // 15) * 15 - 15
    start = end - 3600
    phases = ['none', 'empty', 'populated', 'multiple', 'no_text', 'dropped', 'populated', 'populated']
    with Path(path).open('w') as stream:
        for timestamp in range(start, end + 1, 15):
            state = copy.deepcopy(DEFAULT)
            state['preset'] = phases[min(7, int((timestamp - start) / 450))]
            # OpenMetrics backfill cannot encode Prometheus stale markers.
            # Explicit historical zeros avoid a five-minute lookback at drops.
            state['omit_zeros'] = False
            counters = {'processed': 1000000 + (timestamp-start)*80,
                        'commands': 500000 + (timestamp-start)*40,
                        'execution_ms': 3000000 + (timestamp-start)*240}
            for platform in ('dmc', 'neptune', 'unlabelled'):
                for name, values, value, _ in samples(platform, state, counters):
                    job = 'search-flex-preview' + ('' if platform == 'dmc' else '-' + platform)
                    values.update(job=job, instance='mock:8080')
                    if platform != 'unlabelled':
                        values['cluster'] = 'flex-' + platform + '-demo'
                    stream.write(f'redis_server_{name}{{{labels(values)}}} {value} {timestamp}\n')
        stream.write('# EOF\n')
    print(f'Seeded one hour of fixture history in {path}', flush=True)


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'seed':
        seed(sys.argv[2])
        dashboard = Path(sys.argv[2]).parent / 'dashboard' / 'RediSearchFlex.json'
        dashboard.parent.mkdir(exist_ok=True)
        dashboard.write_text(Path(sys.argv[3]).read_text().replace('${DS_PROMETHEUS}', 'search-flex-preview'))
    else:
        print('Preview controls and metrics listening on :8080', flush=True)
        ThreadingHTTPServer(('0.0.0.0', 8080), Handler).serve_forever()
