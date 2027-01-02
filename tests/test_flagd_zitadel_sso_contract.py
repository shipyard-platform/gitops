"""Contract tests for YAML-only flagd ZITADEL SSO feature flag units (SIT & PROD)."""
from pathlib import Path
import re
import subprocess
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]

FLAGD_IMAGE_RE = re.compile(r"^ghcr\.io/open-feature/flagd:v0\.12\.2@sha256:[0-9a-f]{64}$")


def load_docs(path: Path) -> list[dict]:
    return [doc for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")) if isinstance(doc, dict)]


class TestFlagdZitadelSsoContract(unittest.TestCase):
    def test_zero_json_files_in_repo(self):
        tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
        untracked = subprocess.check_output(
            ["git", "ls-files", "--others", "--exclude-standard", "-z"], cwd=ROOT
        ).decode().split("\0")
        all_files = [p for p in tracked + untracked if p]
        self.assertEqual([p for p in all_files if p.lower().endswith(".json")], [])

    def test_flagd_units_contract(self):
        for env, cluster in (("sit", "sit-k3s-v6"), ("prod", "prod-k3s-v6")):
            ns = f"flagd-{env}"
            base = ROOT / f"services/{cluster}/{ns}"

            # ConfigMap flags.yaml (YAML-only, targeting rule)
            cm = yaml.safe_load((base / "configmap.yaml").read_text(encoding="utf-8"))
            self.assertEqual(cm["kind"], "ConfigMap")
            self.assertEqual(cm["metadata"]["name"], "flagd-flags")
            self.assertEqual(cm["metadata"]["namespace"], ns)
            self.assertEqual(set(cm["data"]), {"flags.yaml"})
            flags_doc = yaml.safe_load(cm["data"]["flags.yaml"])
            flag = flags_doc["flags"]["iam.zitadel_sso_enabled"]
            self.assertEqual(flag["state"], "ENABLED")
            self.assertEqual(flag["defaultVariant"], "off")
            self.assertEqual(flag["variants"], {"on": True, "off": False})
            cond_list = flag["targeting"]["if"]
            self.assertEqual(cond_list[1], "on")
            self.assertEqual(cond_list[2], "off")
            branches = cond_list[0]["or"]
            self.assertIn({"==": [{"var": "email"}, "admin@svc.plus"]}, branches)
            self.assertIn({"==": [{"var": "email_domain"}, "svc.plus"]}, branches)
            self.assertIn(
                {"in": [{"var": "role"}, ["admin", "operator", "superadmin", "internal"]]},
                branches,
            )

            # Deployment (pinned digest, args, non-root, ROFS, resources, probes)
            dep = yaml.safe_load((base / "deployment.yaml").read_text(encoding="utf-8"))
            self.assertEqual(dep["metadata"]["namespace"], ns)
            pod_spec = dep["spec"]["template"]["spec"]
            self.assertFalse(pod_spec["automountServiceAccountToken"])
            self.assertTrue(pod_spec["securityContext"]["runAsNonRoot"])
            ctr = pod_spec["containers"][0]
            self.assertRegex(ctr["image"], FLAGD_IMAGE_RE)
            self.assertEqual(
                ctr["args"],
                [
                    "start",
                    "--port",
                    "8013",
                    "--ofrep-port",
                    "8016",
                    "--management-port",
                    "8014",
                    "--uri",
                    "file:/etc/flagd/flags.yaml",
                ],
            )
            self.assertTrue(ctr["securityContext"]["readOnlyRootFilesystem"])
            self.assertFalse(ctr["securityContext"]["allowPrivilegeEscalation"])
            self.assertEqual(ctr["securityContext"]["capabilities"]["drop"], ["ALL"])
            self.assertEqual(ctr["resources"]["requests"], {"cpu": "10m", "memory": "32Mi"})
            self.assertEqual(ctr["resources"]["limits"], {"cpu": "100m", "memory": "64Mi"})
            self.assertEqual(ctr["livenessProbe"]["httpGet"]["path"], "/healthz")
            self.assertEqual(ctr["readinessProbe"]["httpGet"]["path"], "/readyz")

            # Service ports
            svc = yaml.safe_load((base / "service.yaml").read_text(encoding="utf-8"))
            self.assertEqual(svc["spec"]["type"], "ClusterIP")
            port_map = {p["name"]: p["port"] for p in svc["spec"]["ports"]}
            self.assertEqual(port_map, {"ofrep": 8016, "grpc": 8013, "metrics": 8014})

            # NetworkPolicy: ingress strictly scoped; DNS-only egress
            np = yaml.safe_load((base / "business-networkpolicy.yaml").read_text(encoding="utf-8"))
            self.assertEqual(np["metadata"]["namespace"], ns)
            self.assertEqual(np["spec"]["policyTypes"], ["Ingress", "Egress"])
            ing = np["spec"]["ingress"]
            self.assertEqual(len(ing), 2)
            app_ns = {
                r["namespaceSelector"]["matchLabels"]["kubernetes.io/metadata.name"]
                for r in ing[0]["from"]
            }
            self.assertEqual(app_ns, {f"web-saas-{env}", f"ingress-{env}"})
            self.assertEqual({p["port"] for p in ing[0]["ports"]}, {8016, 8013})
            obs_ns = {
                r["namespaceSelector"]["matchLabels"]["kubernetes.io/metadata.name"]
                for r in ing[1]["from"]
            }
            self.assertEqual(obs_ns, {f"observability-{env}"})
            self.assertEqual({p["port"] for p in ing[1]["ports"]}, {8014})
            eg = np["spec"]["egress"]
            self.assertEqual(len(eg), 1)
            self.assertEqual(
                eg[0]["to"][0]["namespaceSelector"]["matchLabels"]["kubernetes.io/metadata.name"],
                "kube-system",
            )
            self.assertEqual({(p["protocol"], p["port"]) for p in eg[0]["ports"]}, {("UDP", 53), ("TCP", 53)})

    def test_flux_cluster_roots(self):
        # SIT active
        sit_root = ROOT / "environments/clusters/sit-k3s-v6"
        sit_ns = {d["metadata"]["name"] for d in load_docs(sit_root / "namespaces.yaml")}
        self.assertIn("flagd-sit", sit_ns)
        sit_sources = {d["metadata"]["name"]: d for d in load_docs(sit_root / "unit-sources.yaml")}
        self.assertFalse(sit_sources["flagd-sit-config"]["spec"]["suspend"])
        sit_kust = yaml.safe_load((sit_root / "kustomization.yaml").read_text(encoding="utf-8"))
        self.assertIn("flagd-kustomization.yaml", sit_kust["resources"])
        sit_fk = yaml.safe_load((sit_root / "flagd-kustomization.yaml").read_text(encoding="utf-8"))
        self.assertFalse(sit_fk["spec"]["suspend"])
        self.assertFalse(sit_fk["spec"]["wait"])

        # PROD enabled for Phase-1 grayscale rollout (defaultVariant=off, internal allowlist only)
        prod_root = ROOT / "environments/clusters/prod-k3s-v6"
        prod_ns = {d["metadata"]["name"] for d in load_docs(prod_root / "namespaces.yaml")}
        self.assertIn("flagd-prod", prod_ns)
        prod_sources = {d["metadata"]["name"]: d for d in load_docs(prod_root / "unit-sources.yaml")}
        self.assertFalse(prod_sources["flagd-prod-config"]["spec"]["suspend"])
        prod_kust = yaml.safe_load((prod_root / "kustomization.yaml").read_text(encoding="utf-8"))
        self.assertIn("flagd-kustomization.yaml", prod_kust["resources"])
        prod_fk = yaml.safe_load((prod_root / "flagd-kustomization.yaml").read_text(encoding="utf-8"))
        self.assertFalse(prod_fk["spec"]["suspend"])


if __name__ == "__main__":
    unittest.main()
