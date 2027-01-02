# `iam-prod` Secret References (Keys Only — Never Store Values in Git)

Vault KV v2 path: `kv/data/prod/iam/runtime`  
Vault policy: `security/vault/policies/prod-k3s-v6-iam-runtime-reader.yaml`  
Vault JWT role: `security/vault/workload-identities/prod-k3s-v6-iam-runtime-reader.yaml`

| Vault Property | Target K8s Secret | Secret Key | Purpose |
| --- | --- | --- | --- |
| `ZITADEL_MASTERKEY` | `zitadel-masterkey` | `masterkey` | Exactly 32-byte ASCII symmetric encryption key |
| `ZITADEL_PG_PASSWORD` | `zitadel-db-secret` | `config-yaml` (`Database.Postgres.User.Password`) | Runtime PostgreSQL role `zitadel_runtime` |
| `ZITADEL_PG_ADMIN_PASSWORD` | `zitadel-db-secret` | `config-yaml` (`Database.Postgres.Admin.Password`) | Schema setup PostgreSQL role `zitadel_admin` |
| `ZITADEL_LOGIN_SESSION_COOKIE_SECRET` | `zitadel-login-secrets` | `ZITADEL_SESSION_COOKIE_SECRET` | >=32-byte Login UI v2 cookie signing secret |
