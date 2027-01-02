# `ai-gateway-prod` — LiteLLM Phase 1 + ZITADEL JWT + Multi-Cloud IAM

LiteLLM proxy serving `https://ai.svc.plus` (via FluxGate failover -> Flagger Canary) with ZITADEL JWT verification (`https://iam.svc.plus/oauth/v2/keys`) and least-privilege Vault ESO secret delivery.

> **Rollout gate**: `environments/clusters/prod-k3s-v6/ai-gateway-kustomization.yaml` is shipped with `suspend: true` until SIT verification completes.

## 1. ZITADEL `flattenPlatformClaims` Action JS

Configure this as a ZITADEL **Complement Token** Action attached to `Pre access token creation` / `Pre userinfo creation` so LiteLLM and Vault receive flat string claims instead of nested project role objects:

```javascript
/**
 * Flatten ZITADEL project role grants and metadata into flat JWT claims.
 * Required by LiteLLM (ai_tier, quota_bucket) and Vault (roles, actor_type).
 */
function flattenPlatformClaims(ctx, api) {
  const grants = ctx.v1.user.grants;
  const roles = new Set();
  if (grants && grants.grants) {
    for (const grant of grants.grants) {
      if (grant.roles) {
        for (const role of grant.roles) {
          roles.add(role);
        }
      }
    }
  }

  const meta = {};
  if (ctx.v1.user.getMetadata && ctx.v1.user.getMetadata().metadata) {
    for (const entry of ctx.v1.user.getMetadata().metadata) {
      meta[entry.key] = entry.value;
    }
  }

  const actorType = meta.actor_type || "human";
  const aiTier = meta.ai_tier || "free";
  const quotaBucket = meta.quota_bucket || ctx.v1.user.id;

  // Flat claims consumed by Vault JWT/OIDC roles and LiteLLM JWT auth
  api.v1.claims.setClaim("actor_type", actorType);
  api.v1.claims.setClaim("roles", Array.from(roles).sort());
  api.v1.claims.setClaim("ai_tier", aiTier);
  api.v1.claims.setClaim("quota_bucket", quotaBucket);
}
```

LiteLLM maps these fields directly in `configmap.yaml`:
- `user_id_jwt_field`: `sub`
- `team_id_jwt_field`: `ai_tier`
- `end_user_id_jwt_field`: `quota_bucket`
- `allowed_routes`: `/v1/chat/completions`, `/v1/responses`, `/v1/models`, `/v1/embeddings`

## 2. Role Matrix

| Role / Identity | `actor_type` | `roles` claim | Audience | Target Policy / Access |
| --- | --- | --- | --- | --- |
| Human Platform Admin | `human` | `platform:admin` | `vault-ui` | `zitadel-platform-admin-ui` (SIT r/w, PROD read-only, no delete) |
| FinOps Readonly Agent | `machine` | `finops:readonly` | `vault-finops` | `zitadel-finops-readonly-agent` (15m batch STS/WIF tokens) |
| Multi-Cloud IAM Agent | `machine` | `ops:agent` | `vault-multicloud-iam` | `zitadel-multicloud-iam-federation` (15m batch STS/WIF tokens) |
| AI Gateway Inference Client | `human` or `machine` | tier-scoped | `ai-gateway` | LiteLLM `/v1/*` only (`ai_tier` / `quota_bucket` enforced) |
| K3s ESO Runtime Reader | k8s SA | `system:serviceaccount:ai-gateway-prod:ai-gateway-runtime-reader` | `vault-prod-k3s-v6-ai-gateway-runtime-reader` | `prod-k3s-v6-ai-gateway-runtime-reader` |

## 3. Multi-Cloud IAM Federation Contract

- **No static cloud AK/SK** in Git or Pod env: AWS Bedrock uses `AWS_BEDROCK_ROLE_ARN` via STS role assumption; GCP Vertex AI uses `GCP_VERTEX_PROJECT` + `GCP_VERTEX_LOCATION` via Workload Identity Federation.
- **Vault JWT/OIDC federation**: Declarations live in `security/vault/roles/zitadel-*.yaml` and `security/vault/policies/zitadel-*.yaml`.
- **Network boundary**: `/v1/*` is public via FluxGate failover (`ai.svc.plus`, JWT-verified by LiteLLM); `/ui*`, `/team*`, and `/key*` are gated by `ipAllowList` (`100.64.0.0/10`, `10.42.0.0/16`).
- **Egress boundary**: Allowed only to `iam-prod:8080`, `postgresql-prod:5432`, `kube-system:53`, and public HTTPS (`443`, excluding RFC1918 and CGNAT ranges).
