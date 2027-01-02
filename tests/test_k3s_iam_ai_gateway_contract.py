"""Contract tests for K3s ZITADEL IAM, LiteLLM AI Gateway, Vault identities, Flux roots, and FluxGate."""
from pathlib import Path
import subprocess
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]

LITELLM_IMAGE = (
    "ghcr.io/berriai/litellm:main-v1.65.0-stable"
    "@sha256:d781cd3d736b1bd34f9964ebc491a9f91fb8fa140f35d4e6b4176c19dd2b306b"
)

EXPECTED_AI_POOL_KEYS = {
    "LITELLM_MASTER_KEY": "runtime",
    "LITELLM_SALT_KEY": "runtime",
    "DATABASE_URL": "runtime",
    "GOOGLE_AI_PRO_KEY_01": "google-ai-pro",
    "GOOGLE_AI_PRO_KEY_02": "google-ai-pro",
    "GOOGLE_AI_PRO_KEY_03": "google-ai-pro",
    "CODEX_ENTERPRISE_API_KEY": "codex-enterprise",
    "ALIYUN_DASHSCOPE_API_KEY": "multicloud",
    "DEEPSEEK_API_KEY": "multicloud",
    "AWS_BEDROCK_ROLE_ARN": "multicloud",
    "GCP_VERTEX_PROJECT": "multicloud",
    "GCP_VERTEX_LOCATION": "multicloud",
}


def load_docs(path: Path) -> list[dict]:
    return [doc for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")) if isinstance(doc, dict)]


class TestK3sIamAiGatewayContract(unittest.TestCase):
    def test_no_json_or_vault_hcl_files(self):
        tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
        untracked = subprocess.check_output(
            ["git", "ls-files", "--others", "--exclude-standard", "-z"], cwd=ROOT
        ).decode().split("\0")
        all_files = [p for p in tracked + untracked if p]
        self.assertEqual([p for p in all_files if p.lower().endswith(".json")], [])
        self.assertEqual(
            [p for p in all_files if p.startswith("security/vault/") and p.lower().endswith(".hcl")],
            [],
        )

    def test_vault_iam_and_ai_gateway_declarations(self):
        vault_root = ROOT / "security/vault"
        docs = {}
        for path in sorted(vault_root.rglob("*.yaml")):
            doc = yaml.safe_load(path.read_text(encoding="utf-8"))
            self.assertEqual(doc.get("apiVersion"), "security.gitops/v1alpha1", path)
            docs[path.relative_to(vault_root).as_posix()] = doc

        policies = {
            d["metadata"]["name"]: d
            for d in docs.values()
            if d.get("kind") == "VaultACLPolicy"
        }

        for env in ("sit", "prod"):
            ai_pol = policies[f"{env}-k3s-v6-ai-gateway-runtime-reader"]
            ai_paths = [e["path"] for e in ai_pol["spec"]["paths"]]
            for sub in ("runtime", "google-ai-pro", "codex-enterprise", "multicloud"):
                self.assertIn(f"kv/data/{env}/ai-pool/{sub}", ai_paths)
            other = "prod" if env == "sit" else "sit"
            for p in ai_paths:
                self.assertNotIn(f"kv/data/{other}/", p)

            iam_pol = policies[f"{env}-k3s-v6-iam-runtime-reader"]
            iam_paths = [e["path"] for e in iam_pol["spec"]["paths"]]
            self.assertIn(f"kv/data/{env}/iam/runtime", iam_paths)
            for p in iam_paths:
                self.assertNotIn(f"kv/data/{other}/", p)

        expected_k8s_roles = {
            "workload-identities/sit-k3s-v6-iam-runtime-reader.yaml": (
                "system:serviceaccount:iam-sit:iam-runtime-reader",
                "vault-sit-k3s-v6-iam-runtime-reader",
                "sit-k3s-v6-iam-runtime-reader",
            ),
            "workload-identities/sit-k3s-v6-contabo-vps-iam-runtime-reader.yaml": (
                "system:serviceaccount:iam-sit:iam-runtime-reader",
                "vault-sit-k3s-v6-contabo-vps-iam-runtime-reader",
                "sit-k3s-v6-iam-runtime-reader",
            ),
            "workload-identities/prod-k3s-v6-iam-runtime-reader.yaml": (
                "system:serviceaccount:iam-prod:iam-runtime-reader",
                "vault-prod-k3s-v6-iam-runtime-reader",
                "prod-k3s-v6-iam-runtime-reader",
            ),
            "workload-identities/sit-k3s-v6-ai-gateway-runtime-reader.yaml": (
                "system:serviceaccount:ai-gateway-sit:ai-gateway-runtime-reader",
                "vault-sit-k3s-v6-ai-gateway-runtime-reader",
                "sit-k3s-v6-ai-gateway-runtime-reader",
            ),
            "workload-identities/sit-k3s-v6-contabo-vps-ai-gateway-runtime-reader.yaml": (
                "system:serviceaccount:ai-gateway-sit:ai-gateway-runtime-reader",
                "vault-sit-k3s-v6-contabo-vps-ai-gateway-runtime-reader",
                "sit-k3s-v6-ai-gateway-runtime-reader",
            ),
            "workload-identities/prod-k3s-v6-ai-gateway-runtime-reader.yaml": (
                "system:serviceaccount:ai-gateway-prod:ai-gateway-runtime-reader",
                "vault-prod-k3s-v6-ai-gateway-runtime-reader",
                "prod-k3s-v6-ai-gateway-runtime-reader",
            ),
        }
        for rel, (subj, aud, pol) in expected_k8s_roles.items():
            role = docs[rel]
            spec = role["spec"]
            self.assertEqual(spec["bound_subject"], subj, rel)
            self.assertEqual(spec["bound_audiences"], [aud], rel)
            self.assertEqual(spec["token_policies"], [pol], rel)
            self.assertTrue(spec["token_no_default_policy"], rel)
            self.assertEqual(spec["token_type"], "batch", rel)

        zitadel_roles = {
            "roles/zitadel-oidc-platform-admin.yaml": ("oidc", "human", "platform:admin", "zitadel-platform-admin-ui"),
            "roles/zitadel-jwt-finops-readonly-agent.yaml": ("jwt", "machine", "finops:readonly", "zitadel-finops-readonly-agent"),
            "roles/zitadel-jwt-multicloud-iam-agent.yaml": ("jwt", "machine", "ops:agent", "zitadel-multicloud-iam-federation"),
        }
        for rel, (rtype, actor, rclaim, pol) in zitadel_roles.items():
            spec = docs[rel]["spec"]
            self.assertEqual(spec["role_type"], rtype, rel)
            self.assertEqual(spec["bound_claims"]["actor_type"], actor, rel)
            self.assertEqual(spec["bound_claims"]["roles"], rclaim, rel)
            self.assertEqual(spec["token_policies"], [pol], rel)
            self.assertTrue(spec["token_no_default_policy"], rel)
            self.assertIn(pol, policies, rel)

    def test_independent_iam_helmreleases(self):
        for env, cluster, domain in (
            ("sit", "sit-k3s-v6", "iam-sit.svc.plus"),
            ("prod", "prod-k3s-v6", "iam.svc.plus"),
        ):
            ns = f"iam-{env}"
            hr = yaml.safe_load((ROOT / f"services/{cluster}/{ns}/helmrelease.yaml").read_text(encoding="utf-8"))
            self.assertEqual(hr["kind"], "HelmRelease")
            self.assertEqual(hr["metadata"]["name"], "zitadel")
            self.assertEqual(hr["metadata"]["namespace"], ns)
            self.assertEqual(hr["spec"]["releaseName"], "zitadel")
            self.assertEqual(hr["spec"]["targetNamespace"], ns)
            # Independent release decoupled from bundled postgresql/ingress/vault/web-saas
            values = hr["spec"]["values"]
            self.assertFalse(values["postgresql"]["enabled"])
            self.assertFalse(values["ingress"]["enabled"])
            self.assertEqual(values["replicaCount"], 0)
            self.assertEqual(values["login"]["replicaCount"], 0)
            self.assertEqual(values["zitadel"]["configmapConfig"]["ExternalDomain"], domain)
            cfg = values["zitadel"]["configmapConfig"]
            self.assertFalse(cfg["LogStore"]["Access"]["Stdout"]["Enabled"])
            self.assertFalse(cfg["LogStore"]["Execution"]["Stdout"]["Enabled"])
            self.assertEqual(cfg["Instrumentation"]["Trace"]["Exporter"]["Type"], "none")
            self.assertEqual(cfg["Console"]["PostHog"]["URL"], "")
            self.assertEqual(cfg["Console"]["PostHog"]["Token"], "")
            self.assertEqual(cfg["DefaultInstance"]["Limits"]["AuditLogRetention"], "720h")
            self.assertFalse(cfg["DefaultInstance"]["LoginPolicy"]["AllowRegister"])
            self.assertTrue(cfg["DefaultInstance"]["LoginPolicy"]["AllowExternalIdp"])
            self.assertIn({"name": "GOMEMLIMIT", "value": "200MiB"}, values["env"])
            self.assertIn({"name": "NODE_OPTIONS", "value": "--max-old-space-size=160"}, values["login"]["env"])
            login_env_names = [e["name"] for e in values["login"]["env"]]
            self.assertNotIn("NEXT_PUBLIC_BASE_PATH", login_env_names)
            self.assertNotIn("vault-prod", values)
            self.assertNotIn("web-saas", values)

        # Ensure web-saas and vault units do not embed a zitadel HelmRelease
        for other_dir in (
            ROOT / "services/prod-k3s-v6/web-saas-prod",
            ROOT / "services/sit-k3s-v6/web-saas-sit",
            ROOT / "services/prod-k3s-v6/vault-prod",
        ):
            if not other_dir.exists():
                continue
            for path in other_dir.rglob("*.yaml"):
                for doc in load_docs(path):
                    if doc.get("kind") == "HelmRelease":
                        self.assertNotEqual(doc["spec"].get("releaseName"), "zitadel", path)

    def test_zitadel_canary_service_name(self):
        for cluster, ns in (("sit-k3s-v6", "iam-sit"), ("prod-k3s-v6", "iam-prod")):
            docs = load_docs(ROOT / f"services/{cluster}/{ns}/canary-zitadel.yaml")
            canary = next(d for d in docs if d["kind"] == "Canary")
            svc = canary["spec"]["service"]
            self.assertEqual(svc["name"], "zitadel", cluster)
            self.assertEqual(svc["portName"], "h2c", cluster)
            self.assertEqual(svc["port"], 8080, cluster)
        text = (ROOT / "services/prod-k3s-v6/iam-prod/ingressroute.yaml").read_text(encoding="utf-8")
        for doc in load_docs(ROOT / "services/prod-k3s-v6/iam-prod/ingressroute.yaml"):
            for route in doc.get("spec", {}).get("routes", []):
                for s in route.get("services", []):
                    self.assertNotEqual(s.get("name"), "h2c")
        self.assertNotIn("name: h2c", text)

    def test_ai_gateway_unit_contracts(self):
        cases = [
            {
                "env": "sit",
                "cluster": "sit-k3s-v6",
                "ns": "ai-gateway-sit",
                "host": "ai-sit.svc.plus",
                "iam_host": "iam-sit.svc.plus",
                "tls": "shared-observability-tls",
                "jwt_path": "jwt-sit-k3s-sit-k3s-v6",
                "jwt_role": "sit-k3s-v6-ai-gateway-runtime-reader",
                "jwt_aud": "vault-sit-k3s-v6-ai-gateway-runtime-reader",
                "optional": True,
                "vm_ns": "observability-sit",
                "loadtester_ns": "web-saas-sit",
            },
            {
                "env": "prod",
                "cluster": "prod-k3s-v6",
                "ns": "ai-gateway-prod",
                "host": "ai.svc.plus",
                "iam_host": "iam.svc.plus",
                "tls": "console-tls",
                "jwt_path": "jwt-prod-k3s-prod-k3s-v6",
                "jwt_role": "prod-k3s-v6-ai-gateway-runtime-reader",
                "jwt_aud": "vault-prod-k3s-v6-ai-gateway-runtime-reader",
                "optional": False,
                "vm_ns": "observability-prod",
                "loadtester_ns": "web-saas-prod",
            },
        ]

        for c in cases:
            base = ROOT / f"services/{c['cluster']}/{c['ns']}"
            self.assertTrue((base / "README.md").is_file())
            self.assertTrue((base / "SECRETS.md").is_file())
            self.assertIn("flattenPlatformClaims", (base / "README.md").read_text(encoding="utf-8"))

            # Zero literal secrets across all YAML files in unit
            for path in base.glob("*.yaml"):
                for doc in load_docs(path):
                    self.assertNotEqual(doc.get("kind"), "Secret", path)

            # vault-secrets.yaml
            vs_docs = load_docs(base / "vault-secrets.yaml")
            store = next(d for d in vs_docs if d["kind"] == "SecretStore")
            jwt = store["spec"]["provider"]["vault"]["auth"]["jwt"]
            self.assertEqual(jwt["path"], c["jwt_path"])
            self.assertEqual(jwt["role"], c["jwt_role"])
            self.assertEqual(jwt["kubernetesServiceAccountToken"]["audiences"], [c["jwt_aud"]])

            es = next(d for d in vs_docs if d["kind"] == "ExternalSecret")
            self.assertEqual(es["metadata"]["name"], "ai-gateway-litellm-secrets")
            data_map = {item["secretKey"]: item["remoteRef"] for item in es["spec"]["data"]}
            self.assertEqual(set(data_map), set(EXPECTED_AI_POOL_KEYS))
            for key, sub in EXPECTED_AI_POOL_KEYS.items():
                self.assertEqual(data_map[key]["key"], f"{c['env']}/ai-pool/{sub}")
                self.assertEqual(data_map[key]["property"], key)

            # configmap.yaml
            cm = yaml.safe_load((base / "configmap.yaml").read_text(encoding="utf-8"))
            self.assertEqual(cm["metadata"]["name"], "litellm-config")
            cfg = yaml.safe_load(cm["data"]["config.yaml"])
            gs = cfg["general_settings"]
            self.assertTrue(gs["enable_jwt_auth"])
            self.assertEqual(gs["master_key"], "os.environ/LITELLM_MASTER_KEY")
            self.assertEqual(gs["database_url"], "os.environ/DATABASE_URL")
            jwtauth = gs["litellm_jwtauth"]
            self.assertEqual(jwtauth["team_id_jwt_field"], "ai_tier")
            self.assertEqual(jwtauth["end_user_id_jwt_field"], "quota_bucket")
            self.assertEqual(jwtauth["user_id_jwt_field"], "sub")
            self.assertFalse(jwtauth["oidc_userinfo_enabled"])
            self.assertFalse(jwtauth["enforce_scope_based_access"])
            self.assertEqual(
                jwtauth["allowed_routes"],
                ["/v1/chat/completions", "/v1/responses", "/v1/models", "/v1/embeddings"],
            )
            rs = cfg["router_settings"]
            self.assertEqual(rs["routing_strategy"], "least-busy")
            self.assertEqual(rs["num_retries"], 2)
            self.assertEqual(rs["cooldown_time"], 60)
            self.assertTrue(rs["enable_pre_call_checks"])

            model_names = [m["model_name"] for m in cfg["model_list"]]
            self.assertEqual(model_names.count("gemini-pro-pool"), 3)
            for required in (
                "codex-enterprise",
                "bedrock-claude-sonnet",
                "vertex-gemini-pro",
                "aliyun-qwen-max",
                "deepseek-chat",
            ):
                self.assertIn(required, model_names)
            for m in cfg["model_list"]:
                params = m["litellm_params"]
                for k, v in params.items():
                    if k in ("api_key", "aws_role_name", "vertex_project", "vertex_location"):
                        self.assertTrue(str(v).startswith("os.environ/"), (m["model_name"], k, v))

            # deployment.yaml
            dep = yaml.safe_load((base / "deployment.yaml").read_text(encoding="utf-8"))
            self.assertEqual(dep["spec"]["replicas"], 0)
            pod_spec = dep["spec"]["template"]["spec"]
            self.assertTrue(pod_spec["securityContext"]["runAsNonRoot"])
            ctr = pod_spec["containers"][0]
            self.assertEqual(ctr["image"], LITELLM_IMAGE)
            self.assertEqual(ctr["resources"]["requests"], {"cpu": "100m", "memory": "256Mi"})
            self.assertEqual(ctr["resources"]["limits"], {"cpu": "500m", "memory": "512Mi"})
            self.assertEqual(ctr["livenessProbe"]["httpGet"]["path"], "/health/liveliness")
            self.assertEqual(ctr["readinessProbe"]["httpGet"]["path"], "/health/readiness")
            env_map = {e["name"]: e["value"] for e in ctr["env"]}
            self.assertEqual(env_map["JWT_PUBLIC_KEY_URL"], f"https://{c['iam_host']}/oauth/v2/keys")
            self.assertEqual(env_map["JWT_ISSUER"], f"https://{c['iam_host']}")
            self.assertEqual(env_map["JWT_AUDIENCE"], "ai-gateway")
            self.assertEqual(
                ctr["envFrom"],
                [{"secretRef": {"name": "ai-gateway-litellm-secrets", "optional": c["optional"]}}],
            )

            # service.yaml
            svc = yaml.safe_load((base / "service.yaml").read_text(encoding="utf-8"))
            self.assertEqual(svc["spec"]["ports"][0]["port"], 4000)

            # canary-litellm.yaml
            c_docs = load_docs(base / "canary-litellm.yaml")
            mt = next(d for d in c_docs if d["kind"] == "MetricTemplate")
            self.assertEqual(mt["metadata"]["name"], "traefik-error-rate")
            self.assertIn(c["vm_ns"], mt["spec"]["provider"]["address"])
            canary = next(d for d in c_docs if d["kind"] == "Canary")
            self.assertEqual(canary["spec"]["provider"], "traefik")
            self.assertEqual(canary["spec"]["service"]["port"], 4000)
            cmds = " ".join(w["metadata"]["cmd"] for w in canary["spec"]["analysis"]["webhooks"])
            self.assertIn("/health/liveliness", cmds)
            self.assertIn("/health/readiness", cmds)
            for w in canary["spec"]["analysis"]["webhooks"]:
                self.assertIn(c["loadtester_ns"], w["url"])

            # ingressroute.yaml
            ir_docs = load_docs(base / "ingressroute.yaml")
            mw = next(d for d in ir_docs if d["kind"] == "Middleware")
            self.assertEqual(mw["spec"]["ipAllowList"]["sourceRange"], ["100.64.0.0/10", "10.42.0.0/16"])
            ir = next(d for d in ir_docs if d["kind"] == "IngressRoute")
            self.assertEqual(ir["spec"]["tls"]["secretName"], c["tls"])
            v1_route = next(r for r in ir["spec"]["routes"] if "/v1/" in r["match"])
            self.assertIn(c["host"], v1_route["match"])
            self.assertNotIn("middlewares", v1_route)
            admin_route = next(r for r in ir["spec"]["routes"] if "/ui" in r["match"])
            for p in ("/ui", "/team", "/key"):
                self.assertIn(p, admin_route["match"])
            self.assertIn("middlewares", admin_route)
            if c["env"] == "prod":
                ts = next(d for d in ir_docs if d["kind"] == "TraefikService")
                self.assertEqual(ts["metadata"]["name"], "fluxgate-ai-gateway-failover")
                self.assertEqual(v1_route["services"][0]["name"], "fluxgate-ai-gateway-failover")

    def test_zero_prod_leaks_in_sit(self):
        forbidden = (
            "prod/iam",
            "prod/ai-pool",
            "iam-prod",
            "ai-gateway-prod",
            "console-tls",
            "https://iam.svc.plus",
            "https://ai.svc.plus",
            "Host(`iam.svc.plus`)",
            "Host(`ai.svc.plus`)",
            "jwt-prod-k3s",
        )
        for rel in (
            "services/sit-k3s-v6/iam-sit",
            "services/sit-k3s-v6/ai-gateway-sit",
            "services/sit-k3s-v6/overlays/contabo-vps/iam-sit",
            "services/sit-k3s-v6/overlays/contabo-vps/ai-gateway-sit",
        ):
            for path in (ROOT / rel).rglob("*"):
                if path.is_file() and path.suffix in (".yaml", ".yml"):
                    text = path.read_text(encoding="utf-8")
                    for token in forbidden:
                        self.assertNotIn(token, text, f"{path} leaks {token}")

    def test_contabo_overlays_remap_vault_jwt(self):
        for unit in ("iam-sit", "ai-gateway-sit"):
            kust = yaml.safe_load(
                (ROOT / f"services/sit-k3s-v6/overlays/contabo-vps/{unit}/kustomization.yaml").read_text(
                    encoding="utf-8"
                )
            )
            patch = kust["patches"][0]["patch"]
            self.assertIn("jwt-sit-k3s-v6-contabo-vps", patch)
            self.assertIn(f"sit-k3s-v6-contabo-vps-{unit.removesuffix('-sit')}-runtime-reader", patch)

    def test_flux_cluster_roots_and_prod_suspend(self):
        # SIT
        sit_root = ROOT / "environments/clusters/sit-k3s-v6"
        sit_ns = {d["metadata"]["name"] for d in load_docs(sit_root / "namespaces.yaml")}
        self.assertTrue({"iam-sit", "ai-gateway-sit"}.issubset(sit_ns))
        sit_sources = {d["metadata"]["name"]: d for d in load_docs(sit_root / "unit-sources.yaml")}
        self.assertFalse(sit_sources["iam-sit-config"]["spec"]["suspend"])
        self.assertFalse(sit_sources["ai-gateway-sit-config"]["spec"]["suspend"])
        sit_kust = yaml.safe_load((sit_root / "kustomization.yaml").read_text(encoding="utf-8"))
        self.assertIn("iam-kustomization.yaml", sit_kust["resources"])
        self.assertIn("ai-gateway-kustomization.yaml", sit_kust["resources"])
        for fname in ("iam-kustomization.yaml", "ai-gateway-kustomization.yaml"):
            doc = yaml.safe_load((sit_root / fname).read_text(encoding="utf-8"))
            self.assertFalse(doc["spec"]["suspend"], fname)
            self.assertFalse(doc["spec"]["wait"], fname)

        # PROD: Phase-1 canary enables iam-prod; ai-gateway-prod remains suspended
        # until remaining external AI provider keys are seeded in Vault.
        prod_root = ROOT / "environments/clusters/prod-k3s-v6"
        prod_ns = {d["metadata"]["name"] for d in load_docs(prod_root / "namespaces.yaml")}
        self.assertTrue({"iam-prod", "ai-gateway-prod"}.issubset(prod_ns))
        prod_sources = {d["metadata"]["name"]: d for d in load_docs(prod_root / "unit-sources.yaml")}
        self.assertFalse(prod_sources["iam-prod-config"]["spec"]["suspend"])
        self.assertTrue(prod_sources["ai-gateway-prod-config"]["spec"]["suspend"])
        prod_kust = yaml.safe_load((prod_root / "kustomization.yaml").read_text(encoding="utf-8"))
        self.assertIn("iam-kustomization.yaml", prod_kust["resources"])
        self.assertIn("ai-gateway-kustomization.yaml", prod_kust["resources"])
        iam_doc = yaml.safe_load((prod_root / "iam-kustomization.yaml").read_text(encoding="utf-8"))
        ai_doc = yaml.safe_load((prod_root / "ai-gateway-kustomization.yaml").read_text(encoding="utf-8"))
        self.assertFalse(iam_doc["spec"]["suspend"], "iam-kustomization.yaml")
        self.assertTrue(ai_doc["spec"]["suspend"], "ai-gateway-kustomization.yaml")

    def test_fluxgate_iam_and_ai_gateway_blocks(self):
        fg = yaml.safe_load(
            (ROOT / "services/prod-k3s-v6/ingress-prod/fluxgate-helmrelease.yaml").read_text(encoding="utf-8")
        )
        text = fg["spec"]["values"]["config"]["fluxgatefile"]
        self.assertIn("iam.svc.plus {", text)
        self.assertIn("iam-vps-fallback.svc.plus", text)
        self.assertIn("/oauth/v2/keys", text)
        self.assertIn("ai.svc.plus {", text)
        self.assertIn("http://ai-gateway-litellm.ai-gateway-prod.svc.cluster.local:4000", text)
        self.assertGreaterEqual(text.count('respond "Not Found" 404'), 2)

    def test_zitadel_compose_memory_guards(self):
        services = yaml.safe_load((ROOT / "compose/zitadel/docker-compose.yml").read_text(encoding="utf-8"))[
            "services"
        ]
        self.assertEqual(services["zitadel"]["mem_limit"], "256m")
        self.assertEqual(services["zitadel"]["memswap_limit"], "256m")
        self.assertEqual(services["zitadel"]["environment"]["GOMEMLIMIT"], "200MiB")
        self.assertEqual(services["login"]["mem_limit"], "256m")
        self.assertEqual(services["login"]["memswap_limit"], "256m")
        self.assertEqual(services["login"]["environment"]["NODE_OPTIONS"], "--max-old-space-size=160")
        self.assertEqual(services["login"]["environment"]["NEXT_TELEMETRY_DISABLED"], "1")


if __name__ == "__main__":
    unittest.main()
