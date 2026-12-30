#!/usr/bin/env bash
set -euo pipefail
tools="$(mktemp -d "${RUNNER_TEMP:?}/af-tools.XXXXXXXX")"
cd "$tools"
fetch_verified() {
  curl --proto '=https' --proto-redir '=https' --fail --retry 3 -sSL "$1" -o "$2"
  printf '%s  %s\n' "$3" "$2" | sha256sum --check --strict
}
case "${1:?}" in
  cluster)
    fetch_verified https://github.com/k3d-io/k3d/releases/download/v5.9.0/k3d-linux-amd64 k3d 06d8f25bc3a971c4eb29e0ff08429b180402db0f4dec838c9eac427e296800a0
    fetch_verified https://dl.k8s.io/release/v1.35.12/bin/linux/amd64/kubectl kubectl 8f92535a14b567adbda5b48f8192105ad42f53027d9b5f9edb869451809917e6
    fetch_verified https://get.helm.sh/helm-v4.3.3-linux-amd64.tar.gz helm.tar.gz 6cdf79e68da335e67f615c89c9ff090ff4733dbfef5ee8fd5f93ffbdd7460656
    tar -xzf helm.tar.gz --strip-components=1 linux-amd64/helm
    chmod 0755 helm k3d kubectl
    ;;
  scanner)
    fetch_verified https://github.com/aquasecurity/trivy/releases/download/v0.77.0/trivy_0.77.0_Linux-64bit.tar.gz scanner.tar.gz c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6
    tar -xzf scanner.tar.gz trivy
    chmod 0755 trivy
    ;;
  *) exit 2 ;;
esac
echo "$tools" >> "${GITHUB_PATH:?}"
