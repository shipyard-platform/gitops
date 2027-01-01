# Vault KV v2 contract

Vault values are runtime secrets and are not committed to GitOps or IaC. The `kv` mount uses
separate roots per environment:

```text
kv/uat/platform/{oidc,jwt,cloudflare,gcp,observability,gitea}
kv/uat/services/{xconnect,ai-gateway,ads}
kv/prod/platform/{oidc,jwt,cloudflare,gcp,observability,gitea}
kv/prod/services/{xconnect,ai-gateway,ads}
```

UAT maps to `open-platform-uat`; PROD maps to
`open-platform-prod`. There is no `kv/shared` credential path. Shared non-secret
defaults belong in the corresponding GitOps declaration.

## AI Gateway (`litellm-rs` / XWorkmate Remote Desktop) KV v2 contract

New `litellm-rs` / XWorkmate Remote Desktop workloads store centralized upstream provider API keys
and gateway runtime secrets under `kv/<env>/services/ai-gateway/...` (legacy `ai-aggregator` v1
paths remain untouched for existing UAT automation). Allowed `<env>` values are `dev`, `sit`,
`uat`, and `prod`. Do **not** create `kv/shared/ai-gateway/*` or reuse credentials across
environments.

```text
kv/<env>/services/ai-gateway/
├── runtime/
│   └── litellm-rs                    # Gateway master key & database URL (isolated from provider keys)
└── providers/
    ├── google-aistudio               # Google AI Studio API key (aistudio.google.com)
    ├── openai                        # OpenAI API key (project-scoped service account recommended)
    └── deepseek                      # DeepSeek official API key
```

One provider per path minimizes blast radius during rotation or revocation. **Strict No Claude
policy: neither direct Anthropic official API keys (`providers/anthropic`) nor AWS Bedrock
Claude (`providers/aws-bedrock-claude`) are permitted under `ai-gateway`; both paths are
permanently removed and explicitly denied in Vault ACLs.** Every path is configured with
`max_versions=10`.

### Field schemas

#### `kv/<env>/services/ai-gateway/providers/google-aistudio`

| Key | Required | Default / Example | Description |
| --- | --- | --- | --- |
| `api_key` | Yes | `""` (initialized) | API key from https://aistudio.google.com |
| `base_url` | Yes | `https://generativelanguage.googleapis.com/v1beta/openai` | OpenAI-compatible endpoint |
| `gcp_project_id` | Recommended | `""` | Linked GCP project ID for billing & quota correlation |
| `allowed_models` | Recommended | `gemini-2.5-pro,gemini-2.5-flash` | Comma-separated model allowlist |
| `monthly_budget_usd` | Recommended | `100` | Upstream monthly soft budget ceiling |
| `owner` | Yes | `platform-ops` | Secret owner team |
| `rotation_interval_days` | Yes | `90` | Target rotation cadence |
| `rotated_at` | Recommended | `""` (ISO-8601) | Last rotation timestamp |
| `status` | Yes | `pending_key` → `active` | Lifecycle marker |

#### `kv/<env>/services/ai-gateway/providers/openai`

| Key | Required | Default / Example | Description |
| --- | --- | --- | --- |
| `api_key` | Yes | `""` (initialized) | Project-scoped Service Account key (`sk-proj-...`) |
| `base_url` | Yes | `https://api.openai.com/v1` | OpenAI API base URL |
| `organization_id` | Optional | `""` | `org-...` if scoped to a specific org |
| `project_id` | Recommended | `""` | `proj_...` tied to OpenAI console budget cap |
| `allowed_models` | Recommended | `gpt-5,gpt-4.1,o4-mini` | Comma-separated model allowlist |
| `monthly_budget_usd` | Recommended | `200` | Upstream monthly soft budget ceiling |
| `owner` | Yes | `platform-ops` | Secret owner team |
| `rotation_interval_days` | Yes | `90` | Target rotation cadence |
| `rotated_at` | Recommended | `""` (ISO-8601) | Last rotation timestamp |
| `status` | Yes | `pending_key` → `active` | Lifecycle marker |

#### `kv/<env>/services/ai-gateway/providers/deepseek`

| Key | Required | Default / Example | Description |
| --- | --- | --- | --- |
| `api_key` | Yes | `""` (initialized) | DeepSeek official API key |
| `base_url` | Yes | `https://api.deepseek.com` | DeepSeek API base URL |
| `allowed_models` | Recommended | `deepseek-chat,deepseek-reasoner` | Comma-separated model allowlist |
| `monthly_budget_usd` | Recommended | `100` | Upstream monthly soft budget ceiling |
| `owner` | Yes | `platform-ops` | Secret owner team |
| `rotation_interval_days` | Yes | `90` | Target rotation cadence |
| `rotated_at` | Recommended | `""` (ISO-8601) | Last rotation timestamp |
| `status` | Yes | `pending_key` → `active` | Lifecycle marker |

#### `kv/<env>/services/ai-gateway/runtime/litellm-rs`

| Key | Required | Default / Example | Description |
| --- | --- | --- | --- |
| `master_key` | Yes | `""` (initialized) | `LITELLM_MASTER_KEY` for admin virtual-key issuance only (never expose to DSH tenants) |
| `database_url` | Yes | `sqlite:///var/lib/litellm-rs/gateway.db?mode=rwc` | `DATABASE_URL` (SQLite single-node now; switch to remote PostgreSQL on extraction) |
| `owner` | Yes | `platform-ops` | Secret owner team |
| `rotation_interval_days` | Yes | `90` | Target rotation cadence |
| `rotated_at` | Recommended | `""` (ISO-8601) | Last rotation timestamp |
| `status` | Yes | `pending_key` → `active` | Lifecycle marker |

### Three-role Vault policies

| Policy | Consumer | Scope |
| --- | --- | --- |
| `prod-litellm-rs-reader` | `litellm-rs` runtime node / workload identity | Exact `read` on the 4 `kv/data/prod/services/ai-gateway/...` paths only (no `list`, no wildcards, explicit `deny` on `providers/anthropic` and `providers/aws-bedrock-claude`) |
| `prod-ai-gateway-secrets-admin` | Secret owner / protected rotation job | `create`, `update`, `read`, `list` under `kv/{data,metadata}/prod/services/ai-gateway/*` (no `destroy`/`delete`, explicit `deny` on `providers/anthropic` and `providers/aws-bedrock-claude`) |
| `prod-ai-gateway-secrets-auditor` | Security / compliance audit | `read`, `list` on `kv/metadata/prod/services/ai-gateway/*` only (no plaintext `kv/data/*`) |
| `prod-k3s-v6-web-saas-secrets-reader` | Portal Admin BFF ESO (`ai-gateway-admin-secrets`) | Exact `read` on `kv/data/prod/services/ai-gateway/runtime/litellm-rs` only (`master_key`; never `providers/*`) |

```hcl
# prod-litellm-rs-reader
path "kv/data/prod/services/ai-gateway/runtime/litellm-rs" {
  capabilities = ["read"]
}
path "kv/data/prod/services/ai-gateway/providers/google-aistudio" {
  capabilities = ["read"]
}
path "kv/data/prod/services/ai-gateway/providers/openai" {
  capabilities = ["read"]
}
path "kv/data/prod/services/ai-gateway/providers/deepseek" {
  capabilities = ["read"]
}
path "kv/data/prod/services/ai-gateway/providers/anthropic" {
  capabilities = ["deny"]
}
path "kv/data/prod/services/ai-gateway/providers/aws-bedrock-claude" {
  capabilities = ["deny"]
}

# prod-ai-gateway-secrets-admin
path "kv/data/prod/services/ai-gateway/*" {
  capabilities = ["create", "update", "read", "list"]
}
path "kv/metadata/prod/services/ai-gateway/*" {
  capabilities = ["create", "update", "read", "list"]
}
path "kv/data/prod/services/ai-gateway/providers/anthropic" {
  capabilities = ["deny"]
}
path "kv/metadata/prod/services/ai-gateway/providers/anthropic" {
  capabilities = ["deny"]
}
path "kv/data/prod/services/ai-gateway/providers/aws-bedrock-claude" {
  capabilities = ["deny"]
}
path "kv/metadata/prod/services/ai-gateway/providers/aws-bedrock-claude" {
  capabilities = ["deny"]
}

# prod-ai-gateway-secrets-auditor
path "kv/metadata/prod/services/ai-gateway/*" {
  capabilities = ["read", "list"]
}
```

### Runtime environment mapping (`/etc/xworkmate/litellm-rs.env`)

Rendered by Ansible / External Secrets Operator to `0600 root:root`:

| Environment Variable | Vault Source |
| --- | --- |
| `LITELLM_MASTER_KEY` | `kv/prod/services/ai-gateway/runtime/litellm-rs#master_key` |
| `DATABASE_URL` | `kv/prod/services/ai-gateway/runtime/litellm-rs#database_url` |
| `UPSTREAM_GOOGLE_AISTUDIO_API_KEY` | `kv/prod/services/ai-gateway/providers/google-aistudio#api_key` |
| `UPSTREAM_OPENAI_API_KEY` | `kv/prod/services/ai-gateway/providers/openai#api_key` |
| `UPSTREAM_DEEPSEEK_API_KEY` | `kv/prod/services/ai-gateway/providers/deepseek#api_key` |

### Safe population, rotation & revocation

Never pass secret values directly as CLI arguments. Populate via stdin JSON or the Vault UI:

```bash
cat <<'JSON' | vault kv patch kv/prod/services/ai-gateway/providers/openai -
{
  "api_key": "<REPLACE_VIA_SECURE_INPUT>",
  "rotated_at": "2026-12-27T00:00:00Z",
  "status": "active"
}
JSON
```

Verify metadata without reading plaintext values:

```bash
vault kv metadata get kv/prod/services/ai-gateway/providers/openai
```

On suspected exposure: revoke the key in the upstream provider console first, disable the upstream
entry in `/etc/xworkmate/litellm-rs-upstreams.yaml`, rotate the Vault value (`rotated_at` and
`status="active"`), re-render `/etc/xworkmate/litellm-rs.env`, restart `litellm-rs.service`, and
verify `/health`.

## Ads Platform (`ad-tier-signing`) KV v2 contract

The cross-origin ad-tier handoff signing secret (`AD_TIER_SIGNING_SECRET`) is stored under
`kv/<env>/services/ads/runtime/ad-tier-signing`. Allowed `<env>` values are `sit`, `uat`, and
`prod` (PROD: `kv/prod/services/ads/runtime/ad-tier-signing`; UAT/SIT use separate isolated
`kv/uat/services/ads/runtime/ad-tier-signing` and `kv/sit/services/ads/runtime/ad-tier-signing`
records with independently generated keys). Do **not** create `kv/shared/ads/*` or share keys
across environments. Configure `max_versions=10`.

### Field schema (`kv/<env>/services/ads/runtime/ad-tier-signing`)

| Key | Required | Default / Example | Description |
| --- | --- | --- | --- |
| `signing_secret` | Yes | `""` (32-byte CSPRNG hex via `openssl rand -hex 32`) | Runtime env / Worker secret `AD_TIER_SIGNING_SECRET` used to HMAC-sign 60s ad-tier handoff tokens |
| `previous_signing_secret` | Optional | `""` | Reserved dual-key slot for optional zero-drop rotation fallback verification |
| `owner` | Yes | `platform-ops` | Secret owner team |
| `rotation_interval_days` | Yes | `90` | Target rotation cadence |
| `rotated_at` | Recommended | `""` (ISO-8601) | Last rotation timestamp |
| `status` | Yes | `pending_key` → `active` | Lifecycle marker |

### Consumers & exclusions

- **Consumers (authorized)**:
  - `web-saas-console` (K3s `prod-k3s-v6`, `console` container) via standalone `ExternalSecret/portal-ads-handoff-secrets` (secretKeyRef `optional: true`) — serves `console.svc.plus/api/auth/ad-tier-handoff`.
  - `content-service-edge` Cloudflare Worker via `github-actions-content-service-edge-prod` (`hashicorp/vault-action@v4` + stdin-piped `wrangler secret put`) — serves `xworktech.com/{blogs,ebooks}/_api/ad-tier/sync`.
- **Explicitly excluded (must never receive `AD_TIER_SIGNING_SECRET`)**:
  - `accounts`, `billing`, `xconnect-controller` (do **not** add to `ExternalSecret/web-saas-secrets`).
  - OpenNext serverless Workers (`frontend-ssr-{auth,console}-prod`) and `github-actions-opennext-prod-deploy`.

### Three-role Vault policies

| Policy | Consumer | Scope |
| --- | --- | --- |
| `prod-k3s-v6-web-saas-secrets-reader` | `web-saas-console` ESO (`portal-ads-handoff-secrets`) | Exact `read` on `kv/data/prod/services/ads/runtime/ad-tier-signing` only (no `list`, no wildcard; ACL managed on Vault via `github-actions-platform-ops-toolkit-prod-k3s-v6-service-secret-admin`) |
| `github-actions-content-service-edge-prod` | `content-service-edge` deploy workflow (`deploy-content-edge.yml`) | Exact `read` on `kv/data/prod/services/ads/runtime/ad-tier-signing` only (no `list`, no wildcard; declared in `security/vault/policies/github-actions-content-service-edge-prod.yaml`) |
| `prod-ads-secrets-admin` | Secret owner / protected rotation job | `create`, `read`, `update`, `list` on `kv/{data,metadata}/prod/services/ads/*` (no `destroy`/`delete`) |
| `prod-ads-secrets-auditor` | Security / compliance audit | `read`, `list` on `kv/metadata/prod/services/ads/*` only (explicit `deny` on `kv/data/prod/services/ads/*`) |

```hcl
# prod-k3s-v6-web-saas-secrets-reader (append to existing live Vault ACL)
# github-actions-content-service-edge-prod (declared in security/vault/policies/)
path "kv/data/prod/services/ads/runtime/ad-tier-signing" {
  capabilities = ["read"]
}

# prod-ads-secrets-admin
path "kv/data/prod/services/ads/*" {
  capabilities = ["create", "read", "update", "list"]
}
path "kv/metadata/prod/services/ads/*" {
  capabilities = ["create", "read", "update", "list"]
}

# prod-ads-secrets-auditor
path "kv/metadata/prod/services/ads/*" {
  capabilities = ["read", "list"]
}
path "kv/data/prod/services/ads/*" {
  capabilities = ["deny"]
}
```

### Safe population & 90-day rotation runbook (60s handoff token / 24h `xw_ad_tier` cookie)

Never pass secret values as CLI arguments or print them to logs. Populate via stdin JSON:

```bash
NEW_SECRET="$(openssl rand -hex 32)"
printf '{"signing_secret":"%s","previous_signing_secret":"","owner":"platform-ops","rotation_interval_days":"90","rotated_at":"%s","status":"active"}\n' \
  "$NEW_SECRET" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  | vault kv put kv/prod/services/ads/runtime/ad-tier-signing -
unset NEW_SECRET
```

Verify metadata without reading plaintext values:

```bash
vault kv metadata get kv/prod/services/ads/runtime/ad-tier-signing
```

**Rotation cadence (every 90 days)**:

Existing 24h `xw_ad_tier` browser cookies remain valid until natural 24h expiry; only an in-flight
60s handoff redirect during the swap window can fail (failing safely without elevating tier; retrying
sync succeeds immediately).

1. Generate a new 32-byte CSPRNG hex value and update `signing_secret` + `rotated_at` via stdin (`vault kv patch kv/prod/services/ads/runtime/ad-tier-signing -`).
2. Trigger `content-service` `deploy-content-edge.yml` on `main` to sync `AD_TIER_SIGNING_SECRET` to the Cloudflare Worker via stdin.
3. Confirm ESO synced `ExternalSecret/portal-ads-handoff-secrets` (`<=5m`) and rollout-restart `Deployment/web-saas-console` in `web-saas-prod`.
4. Smoke-test the `302` handoff flow -> `xw_ad_tier` cookie set without logging token or secret values.
5. **Optional zero-drop dual-key upgrade**: If even a short retry window is unacceptable, copy the outgoing secret into `previous_signing_secret` and enable optional `AD_TIER_SIGNING_SECRET_PREVIOUS` verification in `content-service-edge` while `web-saas-console` rolls over, then clear `previous_signing_secret` to `""` after 5 minutes.

## AI Aggregator v1 minimal contract

For both `uat` and `prod`, the only AI Aggregator secret paths are:

```text
kv/<env>/ai-aggregator/database/new-api
kv/<env>/ai-aggregator/database/litellm
kv/<env>/ai-aggregator/database/kong
kv/<env>/ai-aggregator/gateway/new-api
kv/<env>/ai-aggregator/gateway/litellm
kv/<env>/ai-aggregator/litellm/providers/openai
kv/<env>/ai-aggregator/litellm/providers/anthropic
kv/<env>/ai-aggregator/litellm/providers/xai
```

The KV v2 API addresses these records as `kv/data/<env>/ai-aggregator/...`.
The database records contain only `dsn`; Gateway records contain New API and
LiteLLM runtime secrets; provider records contain `endpoint` and `api_key` for
OpenAI, Anthropic, and xAI. Kong v1 uses a non-secret JWT public key supplied
by the node image or CMDB, so it does not need a Gateway KV secret. CPA OAuth,
channel tokens, client tokens, and account/instance metadata are not stored
under this namespace: OAuth remains in each CPA node's encrypted local auth
directory, while client and runtime metadata belong in PostgreSQL.

The deprecated `accounts/*`, `instances/*`, `clients/*`, `cpa/*`, and
`database/backup` paths must not be created by new automation. Existing records
are retained only for an explicitly approved migration and revocation process.

| Path | Required keys |
|---|---|
| `kv/<env>/platform/oidc/<account_id>` | `gcp_workload_identity_provider`, `deploy_service_account`, `gcp_oidc_audience` |
| `kv/<env>/serverless/gcp` | `GCP_WORKLOAD_IDENTITY_PROVIDER`, `GCP_SERVICE_ACCOUNT_EMAIL` |
| `kv/<env>/platform/jwt` | `issuer`, `audience`, `signing_key` |
| `kv/<env>/platform/cloudflare` | `api_token`, `account_id`, `zone_id` |
| `kv/<env>/platform/gcp` | `project_id`, `region`, `artifact_registry` |
| `kv/<env>/platform/observability` | `grafana_admin_password`, `remote_write_token` |
| `kv/<env>/platform/gitea` | `url`, `runner_token`, `webhook_secret` |
| `kv/<env>/services/xconnect` | `supabase_url`, `supabase_service_role`, `jwt_audience` |

The UAT and PROD GitHub Actions identities may read only their own environment roots and an
explicit service allowlist. Terraform provisions the project, identity and network; Ansible
configures Vault policies and writes runtime values after deployment. CI logs must never print
secret values or Vault responses.

`GCP_PROJECT_ID` and `GCP_REGION` are non-sensitive and are read from the checked-in GitOps GCP
manifest by the Serverless workflow. They must not be duplicated in `kv/<env>/serverless/gcp`.
