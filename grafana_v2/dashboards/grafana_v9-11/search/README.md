# Redis Search dashboards

## Search on Flex

[RediSearchFlex.json](RediSearchFlex.json) copies [RediSearchQPS.json](RediSearchQPS.json) exactly and appends one expanded row named **Flex** at the bottom. Only the dashboard title and UID change so the two dashboards can coexist. All original panels, queries, row order, expansion states, selectors and defaults are preserved.

The template targets Grafana **11.6.5**, uses built-in panels and retains the original `${DS_PROMETHEUS}` data-source binding. Bind that placeholder to your Prometheus data-source UID when importing or provisioning, following the existing repository setup convention.

The new Flex row contains current Redis availability, index RAM and SST cards, followed by overall usage, VECTOR, TEXT, TAG, NUMERIC, GEO, document-table and MISSING resource sections. RAM and SST storage use separate charts. TEXT and TAG include RAM metadata; NUMERIC and GEO have only memtable RAM and SST storage. Vector RAM lines are unstacked because the total can include shared allocations absent from its components.

The new resource queries work with DMC's `redis` shard label and Neptune's `shard_id` label. They require `db`, `role`, Redis health and Search index-count metrics. Neptune must configure the database-name label. New resource totals include healthy primary shards only. Largest-index measurements are maxima on one primary shard and cannot identify the largest distributed index. Shared disk-cache usage can remain positive after indexes are dropped.

The Flex row supplies zero for omitted resource samples only while the shard reports both healthy Redis and the Search index-count baseline. Unavailable monitoring produces gaps or N/A. Check Redis availability before interpreting totals, which can be incomplete during partial failures. This zero filling does not store additional Prometheus samples.

The original rows retain their existing query behavior, including legacy metric names and aggregations. Their compatibility with Neptune and the missing field-statistics exports remain separate follow-ups; this addition does not change those panels.

Run the [interactive preview](../../../search_flex_preview/README.md) to compare the preserved dashboard and exercise the new Flex row with mock data.
