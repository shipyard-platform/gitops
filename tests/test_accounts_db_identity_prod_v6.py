"""Contract tests for PROD-K3S-V6 Accounts dedicated DB identity and Stage 3 canary isolation."""
from pathlib import Path
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_yaml(rel_path: str):
    return yaml.safe_load((ROOT / rel_path).read_text(encoding='utf-8'))


def load_yaml_all(rel_path: str):
    return [doc for doc in yaml.safe_load_all((ROOT / rel_path).read_text(encoding='utf-8')) if doc]


class AccountsDbIdentityProdV6Test(unittest.TestCase):
    def test_stage3a_vault_policy_role_operation_and_admin_binding(self):
        role_name = 'prod-k3s-v6-accounts-db-reader'
        allowed_path = 'kv/data/prod/services/web-saas-prod/prod-k3s-v6/accounts-db'
        mount = 'jwt-prod-k3s-prod-k3s-v6'
        audience = 'vault-prod-k3s-v6-accounts-db-reader'

        policy = load_yaml(f'security/vault/policies/{role_name}.yaml')
        self.assertEqual(policy['apiVersion'], 'security.gitops/v1alpha1')
        self.assertEqual(policy['kind'], 'VaultACLPolicy')
        self.assertEqual(policy['metadata']['name'], role_name)
        policy_paths = {entry['path']: entry['capabilities'] for entry in policy['spec']['paths']}
        self.assertEqual(
            policy_paths,
            {
                allowed_path: ['read'],
                'auth/token/lookup-self': ['read'],
            },
        )
        self.assertFalse(any('*' in p or 'prod/accounts/runtime' in p or 'postgresql/admin' in p for p in policy_paths))

        jwt_role = load_yaml(f'security/vault/workload-identities/{role_name}.yaml')
        self.assertEqual(jwt_role['apiVersion'], 'security.gitops/v1alpha1')
        self.assertEqual(jwt_role['kind'], 'VaultKubernetesJWTAuthRole')
        self.assertEqual(jwt_role['metadata']['name'], role_name)
        spec = jwt_role['spec']
        self.assertEqual(spec['role_type'], 'jwt')
        self.assertEqual(spec['user_claim'], 'sub')
        self.assertEqual(spec['bound_subject'], 'system:serviceaccount:web-saas-prod:accounts-db-reader')
        self.assertEqual(spec['bound_audiences'], [audience])
        self.assertTrue(spec['token_no_default_policy'])
        self.assertEqual(spec['token_policies'], [role_name])

        op = load_yaml('operations/workload-identities/prod-k3s-v6/accounts-db-reader.yaml')
        self.assertEqual(op['apiVersion'], 'operations.svc.plus/v1alpha1')
        self.assertEqual(op['kind'], 'VaultWorkloadIdentityOperation')
        ident = op['spec']['identity']
        self.assertEqual(ident['mount'], mount)
        self.assertEqual(ident['role'], role_name)
        self.assertEqual(ident['policy'], role_name)
        self.assertEqual(ident['namespace'], 'web-saas-prod')
        self.assertEqual(ident['serviceAccount'], 'accounts-db-reader')
        self.assertEqual(ident['audience'], audience)
        self.assertEqual(ident['allowedPath'], allowed_path)
        self.assertEqual(ident['deniedPath'], 'kv/data/prod/accounts/runtime')
        self.assertNotIn('additionalAllowedPaths', ident)

        admin_policy = load_yaml(
            'security/vault/policies/github-actions-platform-ops-toolkit-prod-k3s-v6-service-secret-admin.yaml'
        )
        admin_paths = {entry['path'] for entry in admin_policy['spec']['paths']}
        self.assertFalse(any('*' in p or p.startswith('kv/') for p in admin_paths))
        self.assertIn(f'sys/policies/acl/{role_name}', admin_paths)
        self.assertIn(f'auth/{mount}/role/{role_name}', admin_paths)
        self.assertIn(f'auth/jwt-prod-k3s-v6/role/{role_name}', admin_paths)

    def test_stage3a_eso_secrets_keep_legacy_untouched_and_add_dedicated_accounts_secret(self):
        docs = load_yaml_all('services/prod-k3s-v6/web-saas-prod/database-vault-secrets.yaml')
        by_kind_name = {(d['kind'], d['metadata']['name']): d for d in docs}

        # Legacy shared resources MUST remain untouched for billing / xconnect-controller / standby.
        legacy_accounts = by_kind_name[('ExternalSecret', 'accounts-db-runtime')]
        self.assertEqual(legacy_accounts['spec']['secretStoreRef']['name'], 'app-database-reader')
        self.assertEqual(
            legacy_accounts['spec']['data'],
            [
                {'secretKey': 'DATABASE_URL', 'remoteRef': {'key': 'prod/accounts/runtime', 'property': 'DATABASE_URL'}},
                {'secretKey': 'POSTGRES_PASSWORD', 'remoteRef': {'key': 'prod/accounts/runtime', 'property': 'POSTGRES_PASSWORD'}},
            ],
        )
        legacy_billing = by_kind_name[('ExternalSecret', 'billing-db-runtime')]
        self.assertEqual(legacy_billing['spec']['secretStoreRef']['name'], 'app-database-reader')
        self.assertEqual(
            legacy_billing['spec']['data'],
            [{'secretKey': 'DATABASE_URL', 'remoteRef': {'key': 'prod/accounts/runtime', 'property': 'DATABASE_URL'}}],
        )

        # Dedicated Accounts ESO identity and ExternalSecret.
        sa = by_kind_name[('ServiceAccount', 'accounts-db-reader')]
        self.assertFalse(sa['automountServiceAccountToken'])

        role = by_kind_name[('Role', 'accounts-db-reader')]
        self.assertEqual(
            role['rules'],
            [{'apiGroups': [''], 'resources': ['serviceaccounts/token'], 'resourceNames': ['accounts-db-reader'], 'verbs': ['create']}],
        )

        binding = by_kind_name[('RoleBinding', 'accounts-db-reader')]
        self.assertEqual(binding['roleRef']['name'], 'accounts-db-reader')
        self.assertEqual(binding['subjects'], [{'kind': 'ServiceAccount', 'name': 'external-secrets', 'namespace': 'external-secrets'}])

        store = by_kind_name[('SecretStore', 'accounts-db-reader')]
        jwt = store['spec']['provider']['vault']['auth']['jwt']
        self.assertEqual(jwt['path'], 'jwt-prod-k3s-prod-k3s-v6')
        self.assertEqual(jwt['role'], 'prod-k3s-v6-accounts-db-reader')
        self.assertEqual(jwt['kubernetesServiceAccountToken']['serviceAccountRef']['name'], 'accounts-db-reader')
        self.assertEqual(jwt['kubernetesServiceAccountToken']['audiences'], ['vault-prod-k3s-v6-accounts-db-reader'])

        ext = by_kind_name[('ExternalSecret', 'accounts-service-db-runtime')]
        self.assertEqual(ext['spec']['secretStoreRef']['name'], 'accounts-db-reader')
        self.assertEqual(ext['spec']['target']['name'], 'accounts-service-db-runtime')
        self.assertEqual(ext['spec']['target']['deletionPolicy'], 'Retain')
        self.assertEqual(
            ext['spec']['data'],
            [
                {
                    'secretKey': 'DATABASE_URL',
                    'remoteRef': {
                        'key': 'prod/services/web-saas-prod/prod-k3s-v6/accounts-db',
                        'property': 'DATABASE_URL',
                    },
                },
                {
                    'secretKey': 'POSTGRES_PASSWORD',
                    'remoteRef': {
                        'key': 'prod/services/web-saas-prod/prod-k3s-v6/accounts-db',
                        'property': 'POSTGRES_PASSWORD',
                    },
                },
            ],
        )

    def test_stage3b_only_accounts_workload_switches_while_billing_controller_standby_untouched(self):
        hr = load_yaml('services/prod-k3s-v6/web-saas-prod/helmrelease.yaml')
        values = hr['spec']['values']

        accounts_wl = values['accounts']['workload']
        self.assertIn('accounts-service-db-runtime', accounts_wl['secretRefs'])
        self.assertNotIn('accounts-db-runtime', accounts_wl['secretRefs'])
        self.assertEqual(accounts_wl['env']['POSTGRES_USER'], 'accounts_runtime')
        self.assertEqual(accounts_wl['env']['ACCOUNTS_SCHEMA_MANAGED'], 'true')
        self.assertEqual(accounts_wl['env']['IMAGE'], accounts_wl['image'])
        self.assertIn('@sha256:', accounts_wl['image'])

        # Billing remains on legacy billing-db-runtime and postgres role.
        billing_wl = values['billing']['workload']
        self.assertIn('billing-db-runtime', billing_wl['secretRefs'])
        self.assertNotIn('accounts-service-db-runtime', billing_wl['secretRefs'])
        self.assertEqual(billing_wl['env']['POSTGRES_USER'], 'postgres')

        # xconnectController remains on legacy accounts-db-runtime and postgres role.
        xc_wl = values['xconnectController']['workload']
        self.assertIn('accounts-db-runtime', xc_wl['secretRefs'])
        self.assertNotIn('accounts-service-db-runtime', xc_wl['secretRefs'])
        self.assertEqual(xc_wl['env']['POSTGRES_USER'], 'postgres')

        # Standby workloads remain on legacy accounts-db-runtime and postgres role.
        standby_docs = load_yaml_all('services/prod-k3s-v6/web-saas-prod/noncore-standby-workloads.yaml')
        standby_deployments = {
            d['metadata']['name']: d for d in standby_docs if d['kind'] == 'Deployment'
        }
        for name in ('web-saas-task-session-orchestrator', 'web-saas-xworkmate-profile-bridge'):
            container = standby_deployments[name]['spec']['template']['spec']['containers'][0]
            env_map = {e['name']: e.get('value') for e in container['env']}
            secret_refs = [ref['secretRef']['name'] for ref in container['envFrom'] if 'secretRef' in ref]
            self.assertEqual(env_map['POSTGRES_USER'], 'postgres')
            self.assertIn('accounts-db-runtime', secret_refs)
            self.assertNotIn('accounts-service-db-runtime', secret_refs)

    def test_stage4_mfa_repair_job_bindings_and_safety_guards(self):
        kust = load_yaml('services/prod-k3s-v6/postgresql-prod/kustomization.yaml')
        self.assertIn('mfa-reset-requests-repair-job.yaml', kust['resources'])

        job = load_yaml('services/prod-k3s-v6/postgresql-prod/mfa-reset-requests-repair-job.yaml')
        self.assertEqual(job['apiVersion'], 'batch/v1')
        self.assertEqual(job['kind'], 'Job')
        self.assertEqual(job['metadata']['namespace'], 'postgresql-prod')
        self.assertEqual(job['spec']['backoffLimit'], 0)

        pod_spec = job['spec']['template']['spec']
        self.assertEqual(pod_spec['restartPolicy'], 'Never')
        self.assertFalse(pod_spec['automountServiceAccountToken'])

        init_c = pod_spec['initContainers'][0]
        self.assertEqual(init_c['name'], 'stage-repair-sql')
        self.assertIn('ghcr.io/shipyard-kit/accounts:', init_c['image'])
        self.assertIn('@sha256:', init_c['image'])
        self.assertTrue(init_c['securityContext']['runAsNonRoot'])
        self.assertTrue(init_c['securityContext']['readOnlyRootFilesystem'])
        self.assertFalse(init_c['securityContext']['allowPrivilegeEscalation'])
        self.assertIn('ALL', init_c['securityContext']['capabilities']['drop'])
        init_script = init_c['args'][0]
        self.assertIn('/app/sql/repairs/mfa-reset-requests.sql', init_script)
        self.assertIn('64e6e5b2adcdedd0116848fa8ed5055f88cb989e35726a513ae9662a61412bf3', init_script)

        main_c = pod_spec['containers'][0]
        self.assertEqual(main_c['name'], 'apply-mfa-repair')
        self.assertIn('ghcr.io/shipyard-kit/postgresql:', main_c['image'])
        self.assertIn('@sha256:', main_c['image'])
        self.assertTrue(main_c['securityContext']['runAsNonRoot'])
        self.assertTrue(main_c['securityContext']['readOnlyRootFilesystem'])
        self.assertFalse(main_c['securityContext']['allowPrivilegeEscalation'])
        self.assertIn('ALL', main_c['securityContext']['capabilities']['drop'])

        env_by_name = {entry['name']: entry for entry in main_c['env']}
        self.assertEqual(env_by_name['PGHOST']['value'], 'postgresql-postgresql')
        self.assertEqual(env_by_name['PGDATABASE']['value'], 'account')
        self.assertEqual(env_by_name['PGUSER']['value'], 'postgres')
        self.assertEqual(env_by_name['PGSSLMODE']['value'], 'require')
        self.assertEqual(
            env_by_name['PGPASSWORD']['valueFrom']['secretKeyRef'],
            {'name': 'postgresql-admin', 'key': 'password'},
        )
        self.assertEqual(env_by_name['REPAIR_SYSTEM_IDENTIFIER']['value'], '7722824870417096744')
        self.assertEqual(env_by_name['REPAIR_DATABASE_OID']['value'], '18175')
        self.assertEqual(env_by_name['REPAIR_EXPECTED_VERSION']['value'], '2026122501')
        self.assertEqual(env_by_name['REPAIR_RUNTIME_ROLE']['value'], 'accounts_runtime')
        self.assertEqual(env_by_name['REPAIR_AUDITOR_ROLE']['value'], 'auditor')

        # Ensure repair job aligns Accounts image with helmrelease accounts workload.
        hr = load_yaml('services/prod-k3s-v6/web-saas-prod/helmrelease.yaml')
        self.assertEqual(init_c['image'], hr['spec']['values']['accounts']['workload']['image'])


if __name__ == '__main__':
    unittest.main()
