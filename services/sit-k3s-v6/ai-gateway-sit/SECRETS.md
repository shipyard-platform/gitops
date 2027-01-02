# `ai-gateway-sit` Secret References (Keys Only — Never Store Values in Git)

Vault KV v2 paths:
- `kv/data/sit/ai-pool/runtime`
- `kv/data/sit/ai-pool/google-ai-pro`
- `kv/data/sit/ai-pool/codex-enterprise`
- `kv/data/sit/ai-pool/multicloud`

Vault policy: `security/vault/policies/sit-k3s-v6-ai-gateway-runtime-reader.yaml`  
Vault JWT role: `security/vault/workload-identities/sit-k3s-v6-ai-gateway-runtime-reader.yaml`  
(Contabo VPS overlay uses `sit-k3s-v6-contabo-vps-ai-gateway-runtime-reader`.)

| Vault Path | Vault Property | Target K8s Secret | Secret Key | Purpose |
| --- | --- | --- | --- | --- |
| `sit/ai-pool/runtime` | `LITELLM_MASTER_KEY` | `ai-gateway-litellm-secrets` | `LITELLM_MASTER_KEY` | LiteLLM admin master key |
| `sit/ai-pool/runtime` | `LITELLM_SALT_KEY` | `ai-gateway-litellm-secrets` | `LITELLM_SALT_KEY` | LiteLLM credential encryption salt |
| `sit/ai-pool/runtime` | `DATABASE_URL` | `ai-gateway-litellm-secrets` | `DATABASE_URL` | PostgreSQL DSN for LiteLLM spend/state |
| `sit/ai-pool/google-ai-pro` | `GOOGLE_AI_PRO_KEY_01` | `ai-gateway-litellm-secrets` | `GOOGLE_AI_PRO_KEY_01` | Google AI Pro pool member 1 |
| `sit/ai-pool/google-ai-pro` | `GOOGLE_AI_PRO_KEY_02` | `ai-gateway-litellm-secrets` | `GOOGLE_AI_PRO_KEY_02` | Google AI Pro pool member 2 |
| `sit/ai-pool/google-ai-pro` | `GOOGLE_AI_PRO_KEY_03` | `ai-gateway-litellm-secrets` | `GOOGLE_AI_PRO_KEY_03` | Google AI Pro pool member 3 |
| `sit/ai-pool/codex-enterprise` | `CODEX_ENTERPRISE_API_KEY` | `ai-gateway-litellm-secrets` | `CODEX_ENTERPRISE_API_KEY` | OpenAI Codex Enterprise API key |
| `sit/ai-pool/multicloud` | `ALIYUN_DASHSCOPE_API_KEY` | `ai-gateway-litellm-secrets` | `ALIYUN_DASHSCOPE_API_KEY` | Aliyun DashScope Qwen Max API key |
| `sit/ai-pool/multicloud` | `DEEPSEEK_API_KEY` | `ai-gateway-litellm-secrets` | `DEEPSEEK_API_KEY` | DeepSeek Chat API key |
| `sit/ai-pool/multicloud` | `AWS_BEDROCK_ROLE_ARN` | `ai-gateway-litellm-secrets` | `AWS_BEDROCK_ROLE_ARN` | AWS IAM role ARN for Bedrock STS assumption |
| `sit/ai-pool/multicloud` | `GCP_VERTEX_PROJECT` | `ai-gateway-litellm-secrets` | `GCP_VERTEX_PROJECT` | GCP project ID for Vertex AI WIF |
| `sit/ai-pool/multicloud` | `GCP_VERTEX_LOCATION` | `ai-gateway-litellm-secrets` | `GCP_VERTEX_LOCATION` | GCP region for Vertex AI endpoint |
