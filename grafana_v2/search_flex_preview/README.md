# Search on Flex interactive preview

Run the production dashboard against Grafana **11.6.5**, real Prometheus and a controllable mock exporter. Docker with Compose is the only dependency; the verification script also needs Python 3.

```sh
cd grafana_v2/search_flex_preview
docker compose up -d
```

Open these pages:

- [Grafana dashboard](http://localhost:13000/d/redis-search-flex?var-cluster=flex-dmc-demo&var-db=42&from=now-1h&to=now&refresh=10s)
- [Mock exporter controls](http://localhost:18080)
- [Prometheus](http://localhost:19090)

If your installation provides Compose as a standalone command, use `docker-compose` in place of `docker compose`.

The preview binds `${DS_PROMETHEUS}` in the catalog JSON to the local data source before file provisioning. Panel queries and layout stay unchanged. The preview link selects the local cluster/database and a one-hour window through URL parameters; the template retains the original dashboard defaults. The preview creates an isolated Docker project with ports bound to localhost. Grafana allows local anonymous editing, so you can inspect queries and change visual settings.

## Changing the data

Use the control page to select an index-lifecycle preset or edit the JSON settings. Settings apply to all three fixture endpoints. Prometheus scrapes every five seconds; the dashboard refreshes every ten seconds. Changes affect new samples. Rate graphs settle over the selected rate interval.

The resource presets contain numeric measurements from a local Search on Flex lifecycle test: no indexes, empty indexes, loaded/flushed indexes, additional indexes, removal of TEXT indexes, and removal of all indexes. The dropped-index fixture preserves measured residual cache usage. The other Search metrics and the multi-shard topology are simulated. No live Redis cluster or credentials are needed.

The main database has two primaries with resource multipliers of 1 and 1.6, plus a replica with multiplier 2. Resource totals in the new Flex row should therefore equal **4.6 times** the selected fixture, and index counts should equal the fixture's schema count. A second database stays empty.

| Cluster | Main database | Labels exercised |
|---|---|---|
| `flex-dmc-demo` | `42` | `db`, `redis`, `role` |
| `flex-neptune-demo` | `demo-search` | `db`, `db_id`, `shard_id`, `role`; health has no role |

Try `omit_zeros: false`, a large `memory_multiplier`, `failed_shards: ["2"]`, all three failed shards, and `scrape_failure: true`. `overrides` accepts resource metric names without `redis_server_`; zero follows `omit_zeros`, while null always omits the sample. This allows changing one field type without dropping its schema. GC bytes can be negative to exercise signed adjustments.

## History and verification

Startup seeds one hour of history into a new TSDB before Prometheus starts. Historical resource zeros are explicit because OpenMetrics backfill cannot represent Prometheus stale markers. Live scrapes omit zeros by default and exercise real staleness and zero filling.

```sh
python3 verify.py
```

The verification asserts that the original dashboard is preserved exactly and only one Flex row is appended. It checks the new row's actual queries with both label shapes, lifecycle transitions, aggregation including replicas, zero omission and failures. It temporarily changes the shared mock controls and restores them on exit. Wait for services to start before running it.

To stop the preview:

```sh
docker compose down
```

To start a fresh review with newly seeded history:

```sh
docker compose down -v
docker compose up -d
```

Use the fresh-review commands after a stopped session rather than reseeding an existing TSDB. UI edits are temporary; update the catalog JSON to retain dashboard changes.

The mock also supplies legacy memory, cursor and GC names used by the unchanged original panels. This supports visual comparison; it does not establish that those legacy metrics are available on a production Neptune deployment.
