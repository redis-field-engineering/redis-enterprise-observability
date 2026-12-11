# Redis Search dashboards

## Search on Flex

Import [RediSearchFlex.json](RediSearchFlex.json) into Grafana and select a Prometheus data source. The dashboard targets **Grafana 11.6.5** and uses built-in panels and classic dashboard JSON. It also supports normal Grafana file provisioning. No additional plugin or experimental layout setting is required.

This is one shared dashboard for DMC and Neptune. It requires Search and exporter builds that expose the Search on Flex resource metrics, the current `search_gc_*` metrics and separate user/internal cursor metrics under the `redis_server_` prefix. The Prometheus data must include `db`, `role`, and either `redis` or `shard_id`. Neptune must configure the exporter's database-name label. `cluster` is optional; select All for sources without it. Choose a specific cluster when database identifiers overlap across clusters.

Select the data source, cluster and database at the top. Overview, Flex resources and Queries are expanded initially. Indexing, cursors, errors, GC and field statistics are available in collapsed rows. Schema counts and per-field failures assume the same field-statistics contract in both exporters.

### Reading the resource panels

- Resource totals include primary shards only. Shard lines use DMC's `redis` label or Neptune's `shard_id` label. Index and schema counts use the maximum across primaries because schemas are replicated.
- TEXT and TAG show RAM metadata, memtables and SST storage. NUMERIC and GEO each show memtables and SST storage. VECTOR, the document table and MISSING have their own sections.
- RAM and SST storage use separate charts. Vector RAM lines are unstacked: the total can include shared allocations absent from the frontend, backend and management components. Memtables are shown separately from the vector RAM components.
- Shared disk-cache usage is separate from index RAM and can remain positive after indexes are dropped. The dashboard does not infer cache capacity or utilization percentages.
- Largest-index RAM and SST measurements are maxima on a single primary shard. They may refer to different indexes. The metrics cannot determine the largest index across the distributed database.

Exporters can omit resource gauges when their value is zero. The dashboard supplies zero only when that shard reports both healthy Redis and the Search index-count baseline. Exporter or Redis unavailability produces gaps or N/A. Check Redis availability before interpreting totals: totals can include only the reporting healthy primaries during a partial failure. Resource zero filling does not store extra Prometheus samples.

Query throughput uses process-counter rates, and database latency is weighted by query volume. No traffic produces N/A latency. Indexing time and GC totals describe currently existing indexes and can decrease when an index is dropped. GC averages are lifetime ratios for those indexes and remain N/A before the first cycle.

For an interactive review without a Redis cluster, run the [mock-data preview](../../../search_flex_preview/README.md). It uses the same dashboard JSON with real Grafana and Prometheus.

## Existing QPS dashboard

[RediSearchQPS.json](RediSearchQPS.json) remains available for existing deployments.
