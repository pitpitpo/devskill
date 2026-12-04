# 🧱 Data Engineering & Analytics (`sections/data-engineering/`)

> **Classification**: Cross-Cutting Data Platform Standard  
> **Target Systems**: Batch and streaming pipelines, CDC, event logs, analytical warehouses and lakehouses  
> **Applicability Scope**: Airflow / Dagster / Prefect-style orchestrators, Kafka-compatible logs, dbt-style SQL transformation, columnar warehouses  

---

## 1. Directory Overview

Operational code answers "what is true now"; data engineering answers "what was true, when did we learn it, and can we recompute it". The two documents here cover moving data (pipelines) and shaping it for analysis (modeling).

```
sections/data-engineering/
├── README.md                        # This index
├── batch-streaming-pipelines.md     # Batch vs streaming, orchestration, CDC/outbox, Kafka semantics, quality & lineage
└── analytics-warehouse-modeling.md  # OLTP vs OLAP, dimensional modeling, SCDs, dbt-style layers, event tracking, cost
```

## 2. Reading Order

1. [`batch-streaming-pipelines.md`](batch-streaming-pipelines.md) — choose the latency class first; it decides the tooling, the failure modes and the cost.
2. [`analytics-warehouse-modeling.md`](analytics-warehouse-modeling.md) — declare grain, model facts and dimensions, test and govern what the pipelines land.

## 3. Invariants Shared by Both Documents

1. **Every task is a pure function of its partition**: re-running it for the same interval replaces, never appends.
2. **Raw data is immutable and replayable**: transformations are derived and can be rebuilt from raw.
3. **At-least-once delivery plus idempotent sinks**: duplicates are expected and absorbed by keys, not prevented by hope.
4. **Schemas are contracts**: changes are compatibility-checked before producers deploy.
5. **PII is classified at ingestion**, not discovered in a dashboard.

<!-- devskill:eof path=sections/data-engineering/README.md read-check=c01f42 -->
