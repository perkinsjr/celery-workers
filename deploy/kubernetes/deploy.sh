#!/bin/sh
set -eu

namespace="${BURBOT_NAMESPACE:-default}"
base_dir="$(CDPATH= cd -- "$(dirname -- "$0")/base" && pwd)"

# The secret is deliberately platform-managed and must exist before deployment.
kubectl --namespace "$namespace" get secret burbot-secrets >/dev/null
kubectl --namespace "$namespace" apply -f "$base_dir/config/configmap.yaml"

# Jobs have immutable pod templates and completed fixed-name Jobs do not rerun.
# Recreate and wait for this release's migration before rolling any workload.
kubectl --namespace "$namespace" delete job burbot-migrate --ignore-not-found --wait=true
kubectl --namespace "$namespace" apply -f "$base_dir/migrations/job.yaml"
kubectl --namespace "$namespace" wait --for=condition=complete job/burbot-migrate --timeout=10m

kubectl --namespace "$namespace" apply -k "$base_dir"
