#!/bin/bash
# Child server (Ubuntu 24.04). Run as root from the child_server folder:
#   bash k8s/setup-child.sh <this server's public IP> <balancer public IP> <join token>
# Adds swap, installs Docker, builds the child's images and joins the balancer's cluster.
# Then, on the balancer:
#   k3s kubectl label node <child hostname> jhoot/child=true
#   k3s kubectl apply -f child.yaml        (copy child_server/k8s/child.yaml there once)
set -euo pipefail
PUBLIC_IP="${1:?usage: setup-child.sh <public ip> <balancer ip> <token>}"
LB_IP="${2:?}"
TOKEN="${3:?}"
SWAP_GB="${SWAP_GB:-16}"
export DEBIAN_FRONTEND=noninteractive
cd "$(dirname "$0")/.."

echo "== Swap and system tuning"
if ! swapon --show | grep -q swapfile; then
  fallocate -l "${SWAP_GB}G" /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  grep -q swapfile /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
cp k8s/sysctl-jhoot.conf /etc/sysctl.d/99-jhoot.conf
sysctl -q --system

echo "== Docker"
if ! command -v docker >/dev/null; then
  apt-get update -qq
  apt-get install -y -qq docker.io docker-buildx docker-compose-v2 wireguard-tools >/dev/null
  systemctl enable --now docker
fi

echo "== Images"
[ -f .env ] || : > .env
bash k8s/build-node.sh agent speech llm

echo "== Join the cluster"
mkdir -p /etc/rancher/k3s
cat > /etc/rancher/k3s/config.yaml <<EOF
docker: true
node-external-ip: $PUBLIC_IP
EOF
if ! command -v k3s >/dev/null; then
  curl -sfL https://get.k3s.io | K3S_URL="https://$LB_IP:6443" K3S_TOKEN="$TOKEN" sh - >/tmp/k3s-install.log 2>&1
else
  systemctl restart k3s-agent
fi
echo "== Child joined as $(hostname)"
