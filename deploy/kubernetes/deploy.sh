#!/bin/sh
set -eu

namespace="${BURBOT_NAMESPACE:-default}"
base_dir="$(CDPATH= cd -- "$(dirname -- "$0")/base" && pwd)"

# Secrets are deliberately platform-managed and must exist before deployment.
for secret in \
  burbot-api-secrets \
  burbot-ingest-secrets \
  burbot-enrichment-secrets \
  burbot-maintenance-secrets \
  burbot-scheduler-secrets \
  burbot-migration-secrets
do
  kubectl --namespace "$namespace" get secret "$secret" >/dev/null
done
kubectl --namespace "$namespace" apply -f "$base_dir/config/configmap.yaml"
kubectl --namespace "$namespace" apply -f "$base_dir/security/serviceaccounts.yaml"
kubectl --namespace "$namespace" apply -f "$base_dir/security/networkpolicies.yaml"

# Jobs have immutable pod templates and completed fixed-name Jobs do not rerun.
# Recreate and wait for this release's migration before rolling any workload.
kubectl --namespace "$namespace" delete job burbot-migrate --ignore-not-found --wait=true
kubectl --namespace "$namespace" apply -f "$base_dir/migrations/job.yaml"
kubectl --namespace "$namespace" wait --for=condition=complete job/burbot-migrate --timeout=10m

kubectl --namespace "$namespace" apply -k "$base_dir"
