# Authentication & IAM

mcp-bigquery uses [Application Default Credentials (ADC)](https://cloud.google.com/docs/authentication/provide-credentials-adc).
Pick whichever path fits you; `mcp-bigquery doctor` checks all of them.

## Option A: Your user account (local development)

1. Install the [Google Cloud SDK](https://cloud.google.com/sdk/docs/install).
2. Log in:

```bash
gcloud auth application-default login
gcloud config set project YOUR_PROJECT_ID
```

3. Verify:

```bash
uvx mcp-bigquery doctor
```

## Option B: Service account key (shared / CI / servers)

```bash
export GOOGLE_APPLICATION_CREDENTIALS="/path/to/key.json"
```

In an MCP host config, point at the key with the environment variable:

```json
{
  "env": {
    "BQ_PROJECT": "your-project-id",
    "GOOGLE_APPLICATION_CREDENTIALS": "/absolute/path/to/key.json"
  }
}
```

!!! warning
    Use **absolute paths** in host configs. GUI hosts rarely inherit your
    shell's working directory or `PATH`/`HOME` resolution you expect.

## Option C: Workload Identity / metadata server (GCE, GKE, Cloud Run)

No files needed — ADC discovers credentials from the platform. Just make
sure the attached service account has the roles below.

## Required permissions (least privilege)

| Capability | Role | Why |
|---|---|---|
| Dry-run jobs (`bq_validate_sql`, `bq_dry_run_sql`) | `roles/bigquery.jobUser` | Create (dry-run) query jobs |
| Metadata (`bq_list_*`, `bq_describe_table`, `bq_get_table_info`) | `roles/bigquery.dataViewer` | Read dataset/table metadata |
| Row preview (`bq_preview_table`, opt-in) | `roles/bigquery.dataViewer` | `tabledata.list` read |

Grant to a user:

```bash
gcloud projects add-iam-policy-binding YOUR_PROJECT \
  --member="user:you@example.com" \
  --role="roles/bigquery.jobUser"
gcloud projects add-iam-policy-binding YOUR_PROJECT \
  --member="user:you@example.com" \
  --role="roles/bigquery.dataViewer"
```

Grant to a service account (replace the member):

```bash
gcloud projects add-iam-policy-binding YOUR_PROJECT \
  --member="serviceAccount:mcp-bigquery@YOUR_PROJECT.iam.gserviceaccount.com" \
  --role="roles/bigquery.jobUser"
```

## Project & location resolution

- Project: per-call `project_id` → `BQ_PROJECT` → `GOOGLE_CLOUD_PROJECT` →
  ADC default project (gcloud config). `mcp-bigquery doctor` shows which one
  was resolved.
- Location: per-call `location` → `BQ_LOCATION` → each dataset's own
  location. Set `BQ_LOCATION` (e.g. `asia-northeast1`) when queries against
  unqualified tables should target a specific region.

## BigQuery API must be enabled

```bash
gcloud services enable bigquery.googleapis.com --project=YOUR_PROJECT
```

If this is missing, BigQuery returns `SERVICE_DISABLED` (403) — `doctor`
surfaces it as a BigQuery API check failure.

## Credentials expire? Quota project?

ADC user credentials (`gcloud auth application-default login`) expire after
a while; re-run the login when `doctor` reports an ADC failure. Run
`gcloud auth application-default login --quota-project-id=YOUR_PROJECT` if
your organization requires a quota project.
