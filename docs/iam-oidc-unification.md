# OIDC-First IAM Unification Runbook (`https://iam.svc.plus`)

This runbook documents the production ZITADEL (`https://iam.svc.plus`) configuration
corresponding to [resources/svc.plus/prod/iam/identity-integrations.yaml](../resources/svc.plus/prod/iam/identity-integrations.yaml).

**Policy**:
- **Workforce / Application Login**: OIDC Authorization Code + PKCE (`S256`) first; SAML 2.0 only where the vendor does not offer OIDC on our plan.
- **Workload / CI / AI Agent Auth**: OIDC JWT (`AssumeRoleWithWebIdentity`, GCP WIF, Vault JWT auth, LiteLLM JWT/PAT); Vault-stored API tokens only where the vendor lacks workload federation.
- **Zero Secrets in Git**: Client secrets, signing keys, and PATs live exclusively in HashiCorp Vault (`kv/iam/prod/...` or `kv/CICD/prod/...`) and are synced via ESO where applicable.

---

## 1. Phase-1 Grayscale: `accounts.svc.plus` as External OIDC IdP in ZITADEL

Prerequisite: `DefaultInstance.LoginPolicy.AllowExternalIdp: true` (enabled in `services/prod-k3s-v6/iam-prod/helmrelease.yaml`) and `accounts` OIDC Provider endpoints (`/.well-known/openid-configuration`, `/oauth/authorize`, `/oauth/token`, `/oauth/userinfo`) deployed.

1. In ZITADEL Console (`https://iam.svc.plus/ui/console`, accessible via Overlay/cluster CIDR) -> **Default Settings -> Identity Providers -> Generic OIDC**:
   - **Name**: `Accounts (svc.plus)`
   - **Issuer**: `https://accounts.svc.plus`
   - **Client ID / Client Secret**: generated in Vault at `kv/iam/prod/accounts/application/application` and matched to `OIDC_PROVIDER_CLIENTS_JSON` on `web-saas-accounts`.
   - **Scopes**: `openid`, `profile`, `email`
   - **ID Attribute**: `sub`
   - **Auto Creation / Auto Update**: enabled for Phase-1 grayscale (`admin@svc.plus` and `@svc.plus` internal users; `accounts.svc.plus` enforces fail-closed grayscale gating on `/oauth/authorize`).
2. Copy the ZITADEL callback URL (`https://iam.svc.plus/ui/v2/login/login/externalidp/callback` or instance-reported callback) into `OIDC_PROVIDER_REDIRECT_URIS` on `accounts.svc.plus`.
3. Enable the provider under **Login Behavior and Security -> External Login**.

---

## 2. Self-Hosted / SaaS OIDC Applications (`accounts`, `console`, `grafana`)

Create one ZITADEL Project (`svc-plus-platform`) with roles (e.g., `platform:admin`, `grafana:admin`, `grafana:editor`, `grafana:viewer`) and enable **Assert Roles on Authentication** so `urn:zitadel:iam:org:project:roles` is emitted in ID/UserInfo claims.

| App | ZITADEL App Type | Redirect URI(s) | Vault Ref |
| --- | --- | --- | --- |
| `accounts` | Web (Code + PKCE) | `https://accounts.svc.plus/api/auth/oauth/zitadel/callback` | `kv/iam/prod/accounts/application/application` |
| `console` | Web (Code + PKCE) | `https://console.svc.plus/api/auth/callback/zitadel` | `kv/iam/prod/console/application/application` |
| `grafana` | Web (Code + PKCE) | `https://grafana.svc.plus/login/generic_oauth` | `kv/iam/prod/grafana/application/application` |

**Grafana Generic OAuth mapping**:
- `auth_url`: `https://iam.svc.plus/oauth/v2/authorize`
- `token_url`: `https://iam.svc.plus/oauth/v2/token`
- `api_url`: `https://iam.svc.plus/oidc/v1/userinfo`
- `role_attribute_path`: check `urn:zitadel:iam:org:project:roles` (`grafana:admin` -> `Admin`, `grafana:editor` -> `Editor`, default `Viewer`).

---

## 3. HashiCorp Vault (`vault.svc.plus`): Workforce OIDC + Workload JWT

1. **Workforce OIDC (`auth/zitadel-oidc`)**:
   - Create ZITADEL Web App `vault-workforce` with Redirect URIs:
     - `https://vault.svc.plus/ui/vault/auth/zitadel-oidc/oidc/callback`
     - `http://localhost:8250/oidc/callback` (Vault CLI local login; note `identity-integrations.yaml` only lists HTTPS URIs per schema)
     - `https://vault.svc.plus/oidc/callback`
   - Store `client_id` / `client_secret` in `kv/iam/prod/vault/workforce/workforce`.
   - Bind `oidc_discovery_url=https://iam.svc.plus`, role `zitadel-oidc-platform-admin` (declared in `security/vault/roles/zitadel-oidc-platform-admin.yaml`), `bound_claims` matching `actor_type=human` and `roles=platform:admin`.
2. **Workload JWT (`auth/jwt`)**:
   - Configure `jwt_validation_pubkeys` or `oidc_discovery_url=https://iam.svc.plus` (JWKS: `https://iam.svc.plus/oauth/v2/keys`).
   - Machine users (ZITADEL Service Users with JWT Profile / Private Key JWT) authenticate against declared Vault JWT roles (`zitadel-jwt-finops-readonly-agent`, `zitadel-jwt-multicloud-iam-agent`) with `token_no_default_policy=true`.

---

## 4. AI Gateway (`ai.svc.plus` / LiteLLM): Workload OIDC JWT / PAT

- LiteLLM verifies bearer JWTs directly against `JWT_PUBLIC_KEY_URL=https://iam.svc.plus/oauth/v2/keys`, `JWT_ISSUER=https://iam.svc.plus`, `JWT_AUDIENCE=ai-gateway`.
- Attach ZITADEL Action `flattenPlatformClaims` to flatten `ai_tier`, `quota_bucket`, and `roles` into top-level JWT claims (`services/prod-k3s-v6/ai-gateway-prod/README.md`).
- Store machine client/PAT metadata under `kv/iam/prod/ai-gateway/workload/workload`.

---

## 5. Cloudflare Zero Trust Access (`cloudflare-access`)

1. In ZITADEL Console -> create Web App `cloudflare-access` (Code + Client Secret):
   - **Redirect URI**: `https://curly-haze-db75.cloudflareaccess.com/cdn-cgi/access/callback` (active Zero Trust org `auth_domain: curly-haze-db75.cloudflareaccess.com`).
   - **Scopes**: `openid`, `profile`, `email`.
   - Store credentials in `kv/iam/prod/cloudflare-access/workforce/workforce`.
2. In Cloudflare Zero Trust -> **Settings -> Authentication -> Login methods -> Add new -> OpenID Connect**:
   - **Auth URL**: `https://iam.svc.plus/oauth/v2/authorize`
   - **Token URL**: `https://iam.svc.plus/oauth/v2/token`
   - **Certificate URL**: `https://iam.svc.plus/oauth/v2/keys`
   - **OIDC Claims**: `email`, `urn:zitadel:iam:org:project:roles`.
3. Cloudflare API automation (Terraform / ExternalDNS / Workers deploy) continues using least-privilege scoped API tokens in `kv/CICD/prod/cloudflare`.

---

## 6. Multi-Cloud Workforce & Workload Federation (`vultr`, `gcp`, `aws`, `linode`, `ucloud-global`)

- **Vultr (Workforce OIDC)**: Create ZITADEL Web App with Redirect URI `https://console.vultr.com/openid/`, configure Vultr Account -> Authentication -> Single Sign-On (OIDC) with `https://iam.svc.plus`; store client metadata in `kv/iam/prod/vultr/workforce/workforce`. API automation stays on `kv/CICD/prod/vultr`.
- **GCP (Workforce OIDC + Workload OIDC WIF)**:
  - Workforce Pool Provider: issuer `https://iam.svc.plus`, OIDC web app client stored in `kv/iam/prod/gcp/workforce/workforce`.
  - Workload Identity Pool Provider: issuer `https://iam.svc.plus`, JWKS `https://iam.svc.plus/oauth/v2/keys`, audience bound to the GCP WIF provider URI; metadata in `kv/iam/prod/gcp/workload/workload`.
- **AWS (Workload OIDC + Workforce SAML)**:
  - Create IAM OIDC Identity Provider for `https://iam.svc.plus` and trust policies using `sts:AssumeRoleWithWebIdentity` (`kv/iam/prod/aws/workload/workload`).
  - Workforce IAM Identity Center uses SAML 2.0 (`oidc_supported: false`) because AWS IAM Identity Center external IdP is SAML-only on this account.
- **Linode (Akamai) & UCloud Global**: Workforce SSO uses SAML 2.0 (`oidc_supported: false`); workload API automation remains on Vault API tokens (`kv/CICD/prod/akamai-cloud/linode`, `kv/CICD/prod/ucloud/project`).

---

## 7. Explicit Non-OIDC Exceptions (Passkey + Vault)

Some SaaS control planes gate SSO/OIDC behind Enterprise tiers and are intentionally excluded from ZITADEL OIDC federation:

- **Cloudflare Dashboard (non-Enterprise plan)**: Cloudflare Zero Trust *Access* (for protecting our own apps) supports Generic OIDC on Free/Standard plans, whereas SSO for the **Cloudflare Dashboard** itself requires an Enterprise plan. Keep Cloudflare Dashboard login on **Passkey (WebAuthn) + Hardware/TOTP MFA + Vault-escrowed recovery codes**.
- **GitHub Organization (non-Enterprise plan)**: GitHub SAML/OIDC SSO requires GitHub Enterprise Cloud. Keep human GitHub accounts on **Passkey + MFA**, and use **GitHub Actions OIDC JWT** (to Vault / AWS / GCP) for CI/CD workloads rather than static PATs.

---

## 8. 3-Repository Ownership & Vault KV Path Boundary

All OIDC-First IAM and Cloudflare Zero Trust Access configurations strictly follow the `shipyard-platform` 3-repo ownership contract (zero secrets in Git, zero hardcoded environments in execution layers):

| Repository | Responsibility | Inputs / Outputs |
| --- | --- | --- |
| `shipyard-platform/gitops` | Plaintext desired topology + non-sensitive Vault KV paths ONLY | `resources/svc.plus/prod/iam/identity-integrations.yaml`, `resources/svc.plus/prod/cloudflare/zero-trust-access.yaml`, `security/vault/roles/*.yaml` |
| `shipyard-platform/iac_modules` | Reusable Terraform/OpenTofu modules for Cloudflare Zero Trust Access (Free) OIDC IdP, Access Apps, Policies, and Service Tokens | Reads GitOps plaintext YAML via variables; reads/writes sensitive OIDC client secrets & service tokens strictly via Vault KV paths |
| `shipyard-platform/playbooks` | Ansible host/cluster runtime execution for XConnect-Gateway CF Access env rendering (`0600` `EnvironmentFile`, `no_log: true`, never `state.json`) & Vault ZITADEL OIDC/JWT auth mount application | Reads GitOps declarations + fetches secrets at runtime from Vault KV paths |
| `ai-workspace-xstream/XConnect-Gateway` | Pure Go binary capability (optional outbound CF Access Service Token headers & inbound CF Access RS256 JWT verifier middleware) | Consumes runtime `XCONNECT_CF_ACCESS_*` env vars rendered by Playbooks (zero hardcoded domains/secrets) |

### Canonical Vault KV v2 Path Alignment (`prod`)

| Consumer | Vault KV v2 Path (`kv/data/...`) | Expected Secret Keys (never committed to Git) |
| --- | --- | --- |
| Cloudflare Zero Trust Access Generic OIDC IdP (`iam.svc.plus`) | `kv/data/iam/prod/cloudflare-access/workforce` | `client_id`, `client_secret` |
| XConnect-Gateway CF Access Service Token | `kv/data/prod/xconnect-gateway/cf-access` | `CF_ACCESS_CLIENT_ID`, `CF_ACCESS_CLIENT_SECRET` |
| Vault Workforce OIDC (`auth/zitadel-oidc`) | `kv/data/iam/prod/vault/workforce/workforce` | `client_id`, `client_secret` |
| Accounts / Console / Grafana OIDC Apps | `kv/data/iam/prod/<app>/application/application` | `client_id`, `client_secret` |

---

## 9. macOS CLI Unified Login (`iam.svc.plus` OIDC + Vault CLI Hub)

Local macOS operator workstations use **Vault OIDC CLI as the single authentication hub** declared in [resources/svc.plus/prod/iam/macos-cli-profiles.yaml](../resources/svc.plus/prod/iam/macos-cli-profiles.yaml) and provisioned by `shipyard-platform/playbooks` (`bootstrap_macos_iam_cli.yml` -> `~/.local/bin/iam-cli`):

1. **Single Human Login**:
   - `iam-cli login` runs `vault login -method=oidc -path=zitadel-oidc role=zitadel-oidc-platform-admin` (redirecting through `https://iam.svc.plus` back to `http://localhost:8250/oidc/callback`).
   - Vault issues a short-lived human token (`1h` TTL, `4h` max TTL) bound to `actor_type=human` and `roles=platform:admin`.
2. **Zero-Disk-Secret Subshell Execution**:
   - `iam-cli exec <provider> -- <cmd...>` fetches short-lived Vault STS/GCP tokens (`aws/sts/platform-admin`, `gcp/token/platform-admin`) or ephemeral KV v2 API tokens (`cf`, `wrangler`, `linode-cli`, `vultr-cli`, `ucloud`, `terraform`) into the child process environment **only**.
   - Secrets are **never** written to `~/.zshrc`, `~/.aws/credentials`, `~/.config/`, or `state.json`, and are never printed to stdout/stderr.
3. **Cloudflare Zero Trust Access CLI**:
   - `iam-cli cf-login <hostname>` invokes `cloudflared access login https://<hostname>` against `curly-haze-db75.cloudflareaccess.com`, federating through ZITADEL Generic OIDC.
4. **Status & Hygiene Check**:
   - `iam-cli status` reports installed vs optional CLIs and remaining Vault token TTL without printing token values.

---

## 10. Validation

```sh
bash scripts/validate-iam-integrations.sh resources/svc.plus/uat/iam/identity-integrations.yaml
bash scripts/validate-iam-integrations.sh resources/svc.plus/prod/iam/identity-integrations.yaml
ruby --disable-gems tests/test_iam_integrations.rb
```
