#!/bin/bash
# Balancer server (Ubuntu 24.04). Run as root from the balancer folder:
#   bash k8s/setup-lb.sh <this server's public IP>
# Installs Docker and k3s, builds the balancer's images and deploys them.
# Child servers join afterwards with child_server/k8s/setup-child.sh.
set -euo pipefail
PUBLIC_IP="${1:?usage: setup-lb.sh <public ip>}"
export DEBIAN_FRONTEND=noninteractive
cd "$(dirname "$0")/.."

echo "== System tuning for many connections"
cp k8s/sysctl-jhoot.conf /etc/sysctl.d/99-jhoot.conf
sysctl -q --system

echo "== Docker"
if ! command -v docker >/dev/null; then
  apt-get update -qq
  apt-get install -y -qq docker.io docker-buildx docker-compose-v2 wireguard-tools >/dev/null
  systemctl enable --now docker
fi

echo "== Config"
grep -q '^ARI_PASSWORD=[0-9a-f]\{32\}$' .env 2>/dev/null || printf 'ARI_PASSWORD=%s\n' "$(openssl rand -hex 16)" > .env

echo "== Images"
bash k8s/build-node.sh api controller telephony
[ -d web ] && docker build -q -t jhoot/web:1 web >/dev/null

echo "== Kubernetes (k3s server; nodes talk over WireGuard on their public IPs)"
mkdir -p /etc/rancher/k3s
cat > /etc/rancher/k3s/config.yaml <<EOF
docker: true
node-external-ip: $PUBLIC_IP
flannel-backend: wireguard-native
flannel-external-ip: true
EOF
if command -v k3s >/dev/null; then systemctl restart k3s; else curl -sfL https://get.k3s.io | sh - >/tmp/k3s-install.log 2>&1; fi
until k3s kubectl get node 2>/dev/null | grep -q ' Ready'; do sleep 3; done
k3s kubectl label --overwrite "node/$(hostname)" jhoot/lb=true

echo "== Deploy"
k3s kubectl apply -f k8s/config.yaml
k3s kubectl -n jhoot create secret generic jhoot-secret \
  --from-literal=ARI_PASSWORD="$(grep '^ARI_PASSWORD=' .env | cut -d= -f2)" \
  --dry-run=client -o yaml | k3s kubectl apply -f -
k3s kubectl apply -f k8s/lb.yaml
[ -d web ] && k3s kubectl apply -f web/web.yaml
echo "== Balancer ready. Join token for children:"
cat /var/lib/rancher/k3s/server/node-token
