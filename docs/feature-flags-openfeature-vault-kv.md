# Multi-Backend OpenFeature Vault KV v2 Path Contract & ACL Policies

This document defines the canonical, zero-secret Vault KV v2 contract and three-role ACL policy set for vendor-neutral OpenFeature feature flags across XWorkmate (`dsh-gfeature-flags` optional plugin) and Portal (`src/server/featureFlags/provider.ts`). It does **not** alter the existing `kv/<env>/services/ai-gateway/` contract documented in [`docs/vault-kv-paths.md`](vault-kv-paths.md).

## Architecture Overview

```text
Business Code (OpenFeature Client + defaultValue)
  -> OpenFeature API + Global Hooks (after/error -> OTel/log/RUM context, zero PII/secrets)
  -> FEATURE_FLAG_BACKEND: flagd | ofrep | cloudflare-flagship | guance-gfeature | fallback
```

Backends are swapped strictly via `FEATURE_FLAG_BACKEND` and env-injected Vault secrets, with zero-crash degradation to declarative fallback defaults whenever credentials are unset or upstream evaluation fails (`401`/`403`/`503`/timeout).

## Canonical Vault KV v2 Paths (`kv/<env>/services/feature-flags/`)

KV v2 API addresses each record as `kv/data/<env>/services/feature-flags/<subpath>`. Configure `max_versions=10` on every path. Never commit plaintext tokens or read secret values into CI/CD logs.

| Path (`kv/<env>/services/feature-flags/...`) | Purpose | Expected Keys | Notes / Status |
| --- | --- | --- | --- |
| `runtime/gfeature` | Guance GFeature DataWay backend (`FEATURE_FLAG_BACKEND=guance-gfeature`) | `endpoint`, `client_token`, `project`, `environment`, `workspace_id`, `mode`, `otel_metrics_temporality`, `status`, `rotated_at` | `workspace_id: wksp_8270856bbed0450ca7aac1c6e9d9b1ca`, `environment: xworkmate_web_canary_cohort`, `mode: local_snapshot`, `otel_metrics_temporality: delta`, `status: pending_token` |
| `backends/flagd` | Optional self-hosted `flagd` HTTP/OFREP backend (`FEATURE_FLAG_BACKEND=flagd`) | `endpoint`, `host`, `port`, `auth_token` (optional), `status` | Default port `8013` (OFREP/Connect HTTP); switched via `FEATURE_FLAG_BACKEND=flagd` |
| `backends/ofrep` | Optional vendor-neutral OFREP backend (`FEATURE_FLAG_BACKEND=ofrep`) | `endpoint`, `auth_token` (optional), `status` | Evaluates `/ofrep/v1/evaluate/flags/<key>` |
| `backends/cloudflare-flagship` | Optional Cloudflare Flagship backend (`FEATURE_FLAG_BACKEND=cloudflare-flagship`) | `endpoint`, `api_token` (optional), `account_id`, `status` | OpenFeature/OFREP-compatible HTTP evaluation |
| `admin/control-api` | Local DSH operator control API bearer auth | `XWORKMATE_FLAGS_ADMIN_TOKEN`, `rotated_at` | CSPRNG high-entropy token; **90d rotation** |
| `flags/panel-ai-workspace-cloud-web` | Non-secret flag definition / rollback baseline metadata | `type`, `default_value`, `rules`, `owner`, `updated_at` | Boolean, hyphenated key, default `false` — see rules below |
| `flags/xworkmate-web-canary-cohort` | Non-secret flag definition / rollback baseline metadata | `type`, `default_value`, `rules`, `owner`, `updated_at` | String, hyphenated key, default `stable` — see rules below |

## Canonical Flag Definitions & Rollout Rules

Guance Feature Flags requires **hyphenated** keys (no underscores).

### 1. `panel-ai-workspace-cloud-web` (`boolean`)
- **Default**: `false`
- **Rule #1**: `role in ["admin", "operator"]` -> `true` (`100%`)
- **Rule #2**: `all` -> `true` (`10%`) / `false` (`90%`)
- **Fail-safe fallback**: `false` (Portal renders standalone launch card to `https://xworkmate-remote-desktop.svc.plus`)

### 2. `xworkmate-web-canary-cohort` (`string`)
- **Default**: `"stable"`
- **Rule #1**: `role in ["admin", "operator"]` -> `"canary"` (`100%`)
- **Fail-safe fallback**: `"stable"` (routes to `:3000` instead of on-demand `:3001`)

## OTel Delta Metrics Contract (for Guance GFeature / DataWay)

- `@opentelemetry/api`: `1.9.1`
- `OTEL_EXPORTER_OTLP_METRICS_TEMPORALITY_PREFERENCE=delta`
- `OTEL_EXPORTER_OTLP_HEADERS="X-Token=<from-vault>,To-Headless=true"`
- Strictly exclude raw emails, session cookies, and tokens from OpenFeature targeting attributes and global hook telemetry payloads.

## Three-Role Least-Privilege ACL Policies

Enforce environment isolation (`prod` identities cannot read `uat`/`sit` paths and vice versa).

### 1. `prod-feature-flags-reader` (Portal & DSH runtime workloads)

```hcl
path "kv/data/prod/services/feature-flags/runtime/gfeature" {
  capabilities = ["read"]
}

path "kv/data/prod/services/feature-flags/backends/*" {
  capabilities = ["read"]
}

path "kv/data/prod/services/feature-flags/flags/*" {
  capabilities = ["read"]
}

path "kv/data/prod/services/feature-flags/admin/control-api" {
  capabilities = ["deny"]
}
```

### 2. `prod-feature-flags-admin` (Authorized release operators & 90d rotation workflow)

```hcl
path "kv/data/prod/services/feature-flags/*" {
  capabilities = ["create", "read", "update"]
}

path "kv/metadata/prod/services/feature-flags/*" {
  capabilities = ["read", "list"]
}

path "kv/delete/prod/services/feature-flags/*" {
  capabilities = ["update"]
}
```

### 3. `prod-feature-flags-auditor` (Read-only metadata & compliance auditing)

```hcl
path "kv/metadata/prod/services/feature-flags/*" {
  capabilities = ["read", "list"]
}

path "kv/data/prod/services/feature-flags/*" {
  capabilities = ["deny"]
}
```

## Rotation & Incident Response

- **`admin/control-api` (`XWORKMATE_FLAGS_ADMIN_TOKEN`)**: rotate every 90 days via CSPRNG injection (`no_log: true`, atomic `0600` env file) and restart only the affected flag admin endpoint.
- **`runtime/gfeature` (`client_token`)**: once provisioned, update `status: "active"` and `rotated_at` via Vault KV v2 metadata-safe write; verify `GET /api/xworkmate/flags/diagnostics` (`admin`/`operator` only) reports `providerStatus: "ready"` without echoing the token.
- **Instant Rollback**: switch `FEATURE_FLAG_BACKEND=fallback` or invoke `POST /api/xworkmate/flags/rollback` / `gfeature-cli rollback` to revert immediately without redeploying workloads.
