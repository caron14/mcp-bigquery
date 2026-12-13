# Usage Guide

| Goal | Tool |
|---|---|
| Validate and estimate cost in one request | `bq_dry_run_sql` |
| Validate only | `bq_validate_sql` |
| Check for common issues locally | `bq_validate_query_syntax` |
| Find dependencies locally | `bq_extract_dependencies` |

Use `project.dataset.table` as `table_id` or `project.dataset` as `dataset_id`.
If you also supply individual IDs, they must match. Pass `detail: true` to
list tools for full metadata. In demo mode, results are simulated.

## SQL Validation

The `bq_validate_sql` tool validates BigQuery SQL syntax without executing queries.

### Basic Validation

```json
{
  "tool": "bq_validate_sql",
  "arguments": {
    "sql": "SELECT name, age FROM analytics.users WHERE age > 18"
  }
}
```

**Valid Response:**
```json
{
  "isValid": true
}
```

When validation fails, inspect `error.message` and `error.location` if present.
See [troubleshooting](troubleshooting.md) for common errors.

### Common Syntax Errors

| Error | Example | Fix |
|-------|---------|-----|
| Missing FROM | `SELECT * users` | Add `FROM` keyword |
| Invalid identifier | `SELECT user-name` | Use backticks: `` `user-name` `` |
| Unclosed string | `WHERE name = 'John` | Close the string: `'John'` |
| Reserved keyword | `SELECT select FROM t` | Use backticks: `` `select` `` |

## Dry-Run Analysis

Call `bq_dry_run_sql` once for validation, cost and output columns. If it returns an error, fix the SQL or configuration before retrying. Set `MCP_BQ_COST_WARN_USD` to flag estimates over your budget.

### Cost Estimation

```json
{
  "tool": "bq_dry_run_sql",
  "arguments": {
    "sql": "SELECT * FROM `bigquery-public-data.samples.shakespeare`",
    "pricePerTiB": 5.0
  }
}
```

**Example response (abridged)**
```json
{
  "totalBytesProcessed": 2654199,
  "usdEstimate": 0.000012,
  "referencedTables": [
    {
      "project": "bigquery-public-data",
      "dataset": "samples",
      "table": "shakespeare"
    }
  ],
  "schemaPreview": [
    {"name": "word", "type": "STRING", "mode": "NULLABLE"},
    {"name": "word_count", "type": "INT64", "mode": "NULLABLE"},
    {"name": "corpus", "type": "STRING", "mode": "NULLABLE"},
    {"name": "corpus_date", "type": "INT64", "mode": "NULLABLE"}
  ]
}
```

### Cost Optimization Tips

1. **Use partitioned tables** - Filter by partition column to reduce scan
   ```sql
   SELECT * FROM events 
   WHERE date = '2024-01-01'  -- Partition column
   ```

2. **Select only needed columns** - Avoid `SELECT *`
   ```sql
   -- Bad: Scans all columns
   SELECT * FROM large_table
   
   -- Good: Scans only 2 columns
   SELECT id, name FROM large_table
   ```

3. **Use clustering** - Filter by clustered columns for efficiency
   ```sql
   SELECT * FROM sales
   WHERE region = 'US'  -- Clustered column
   AND product_id = 123
   ```

## Using Parameters

Both tools support parameterized queries for safe, reusable SQL.

### Basic Parameters

```json
{
  "tool": "bq_validate_sql",
  "arguments": {
    "sql": "SELECT * FROM analytics.orders WHERE date = @date AND status = @status",
    "params": {
      "date": "2024-01-01",
      "status": "completed"
    }
  }
}
```

### Array Parameters

```json
{
  "tool": "bq_validate_sql",
  "arguments": {
    "sql": "SELECT * FROM analytics.products WHERE category IN UNNEST(@categories)",
    "params": {
      "categories": ["electronics", "books", "clothing"]
    }
  }
}
```

### Struct Parameters

```json
{
  "tool": "bq_validate_sql",
  "arguments": {
    "sql": "SELECT * FROM analytics.users WHERE address.city = @filter.city",
    "params": {
      "filter": {
        "city": "New York",
        "state": "NY"
      }
    }
  }
}
```

**Note (v0.8.0):** Parameters keep their JSON types — numbers become
`INT64`/`FLOAT64`, booleans `BOOL`, date-like strings (`2024-01-01`) `DATE`,
lists `ARRAY`, and objects `STRUCT`. To force a scalar type, wrap the value:
`"count": {"type": "STRING", "value": 42}`.

## Advanced Queries

### CTEs and Window Functions

```sql
WITH monthly_sales AS (
  SELECT 
    DATE_TRUNC(sale_date, MONTH) as month,
    SUM(amount) as total_sales
  FROM sales
  GROUP BY month
)
SELECT 
  month,
  total_sales,
  LAG(total_sales) OVER (ORDER BY month) as previous_month,
  total_sales - LAG(total_sales) OVER (ORDER BY month) as growth
FROM monthly_sales
ORDER BY month DESC
```

### MERGE Statements

```sql
MERGE target_table T
USING source_table S
ON T.id = S.id
WHEN MATCHED THEN
  UPDATE SET T.value = S.value, T.updated_at = CURRENT_TIMESTAMP()
WHEN NOT MATCHED THEN
  INSERT (id, value, created_at)
  VALUES (S.id, S.value, CURRENT_TIMESTAMP())
```

### DDL Validation

```sql
CREATE OR REPLACE TABLE dataset.new_table
PARTITION BY DATE(created_at)
CLUSTER BY user_id, region
AS
SELECT * FROM dataset.source_table
WHERE created_at >= '2024-01-01'
```

## Working with Different SQL Types

### Standard SQL (Default)

```json
{
  "tool": "bq_validate_sql",
  "arguments": {
    "sql": "SELECT * FROM `project.dataset.table` WHERE date > '2024-01-01'"
  }
}
```

### DML Operations

```sql
-- INSERT
INSERT INTO table_name (col1, col2)
VALUES ('value1', 'value2')

-- UPDATE
UPDATE table_name
SET column1 = 'new_value'
WHERE condition

-- DELETE
DELETE FROM table_name
WHERE date < '2024-01-01'
```

### Scripting

```sql
DECLARE x INT64 DEFAULT 0;
DECLARE y STRING;

SET x = 5;
SET y = 'Hello';

IF x > 0 THEN
  SELECT CONCAT(y, ' World') as greeting;
END IF;
```

## Error handling

Check `error.code` and `error.message` before reading the estimate. Use the
`hint` when available. For missing tables, list the dataset first. For
missing columns, describe the table. See [troubleshooting](troubleshooting.md).

## SQL Analysis

### Dependency Extraction

Extract table and column dependencies with `bq_extract_dependencies`:

```json
{
  "tool": "bq_extract_dependencies",
  "arguments": {
    "sql": "SELECT u.name, o.total FROM users u JOIN orders o ON u.id = o.user_id"
  }
}
```

### Enhanced Syntax Validation

Get detailed validation with suggestions using `bq_validate_query_syntax`:

```json
{
  "tool": "bq_validate_query_syntax",
  "arguments": {
    "sql": "SELECT * FROM users LIMIT 10"
  }
}
```

## Schema Discovery

### List Datasets

Discover available datasets with `bq_list_datasets`:

```json
{
  "tool": "bq_list_datasets",
  "arguments": {
    "project_id": "my-project",
    "max_results": 10
  }
}
```

### Browse Tables

Explore tables in a dataset with `bq_list_tables`:

```json
{
  "tool": "bq_list_tables",
  "arguments": {
    "dataset_id": "analytics",
    "table_type_filter": ["TABLE", "VIEW"]
  }
}
```

### Describe Table Schema

Get detailed schema information with `bq_describe_table`:

```json
{
  "tool": "bq_describe_table",
  "arguments": {
    "table_id": "users",
    "dataset_id": "analytics",
    "format_output": true
  }
}
```

### Comprehensive Table Info

Access all table metadata with `bq_get_table_info`:

```json
{
  "tool": "bq_get_table_info",
  "arguments": {
    "table_id": "users",
    "dataset_id": "analytics"
  }
}
```

### Preview Table Data

Get a preview of table data without running a query job with `bq_preview_table`. This tool is **completely cost-free** as it uses BigQuery's row listing API instead of scanning query data.

!!! warning "Security Opt-in Required"
    To prevent unintended exposure of sensitive data, this tool is disabled by default and hidden from the tool list while disabled. You must explicitly opt in by setting the environment variable `MCP_BQ_ENABLE_PREVIEW=true` in your server environment (demo mode also enables it against sample data).

```json
{
  "tool": "bq_preview_table",
  "arguments": {
    "dataset_id": "analytics",
    "table_id": "users",
    "max_results": 5
  }
}
```

Response includes sample rows (maximum of 10 rows):
```json
{
  "dataset_id": "analytics",
  "table_id": "users",
  "project": "your-project-id",
  "rows": [
    {
      "user_id": 1,
      "name": "Alice",
      "created_at": "2024-01-01T00:00:00"
    },
    {
      "user_id": 2,
      "name": "Bob",
      "created_at": "2024-01-02T00:00:00"
    }
  ]
}
```

## Advanced Features

### Working with Nested Fields

Handle RECORD and ARRAY types:

```sql
SELECT 
  user.name,
  user.address.city,
  ARRAY_LENGTH(user.tags) as tag_count
FROM users_with_nested_data
```

### Partitioning and Clustering

Identify partitioned tables:

```json
{
  "tool": "bq_describe_table",
  "arguments": {
    "table_id": "events",
    "dataset_id": "analytics"
  }
}
```

Response includes partitioning details:
```json
{
  "partitioning": {
    "type": "DAY",
    "field": "event_date",
    "require_partition_filter": true
  },
  "clustering_fields": ["user_id", "event_type"]
}
```

## Next Steps

- Read [Development Guide](development.md) for contributing
