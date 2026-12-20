#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
export PATH="$PWD/.local/bin:$PATH"
mkdir -p .local/bin results
download() {
    local url="$1" file="$2" digest="$3"
    if ! echo "$digest  $file" | sha256sum --status -c - 2>/dev/null; then
        curl -fsSL --retry 2 -o "$file" "$url"
    fi
    echo "$digest  $file" | sha256sum -c -
}
download https://github.com/cert-manager/cmctl/releases/download/v2.7.0/cmctl_linux_amd64 .local/bin/cmctl d6eddda2b2357183f80596e7cc6e9ec2a385feb1fe1f88511131e1ef24191b47
chmod 700 .local/bin/cmctl
download https://github.com/cert-manager/cert-manager/releases/download/v1.22.0/cert-manager.yaml .local/manager.yaml 31988d40b809e2a07393c3fbcb954601bc262fb50e2c6bfb394f8acf57a348fd
run=$(mktemp -d "$PWD/.local/run.XXXXXXXX")
export KUBECONFIG="$run/kubeconfig"
name="rotation-$(openssl rand -hex 5)"
export LAB_CONTEXT="kind-$name"
trap 'kind delete cluster --name "$name" --kubeconfig "$KUBECONFIG" && rm -rf -- "$run"' EXIT
kind create cluster --name "$name" --image kindest/node:v1.35.8@sha256:07b2536e30b803ed61d1677a79df6115f798ce64c80f9e22f6ed45afd09323c0 --kubeconfig "$KUBECONFIG" --wait 120s
images=()
while read -r tag digest; do
    image="${tag%:*}@sha256:$digest"
    docker image inspect "$image" >/dev/null 2>&1 || docker pull -q "$image"
    if [[ $(docker image inspect "$tag" --format '{{.Id}}' 2>/dev/null || true) != "$(docker image inspect "$image" --format '{{.Id}}')" ]]; then
        docker tag "$image" "$tag"
    fi
    images+=("$tag")
done < images.lock
kind load docker-image --name "$name" "${images[@]}"
kubectl --context "$LAB_CONTEXT" apply --server-side -f .local/manager.yaml > "$run/install.log"
cmctl check api --wait=150s
kubectl --context "$LAB_CONTEXT" create namespace rotation
kubectl --context "$LAB_CONTEXT" -n rotation apply -f certificates.yaml
kubectl --context "$LAB_CONTEXT" -n rotation wait --for=condition=Ready certificate/gateway --timeout=120s
python3 rehearsal.py
