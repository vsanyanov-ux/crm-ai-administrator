#!/bin/bash
set -e
export DEBIAN_FRONTEND=noninteractive

echo "=== 1. Updating apt packages ==="
sudo apt-get update -y
sudo apt-get install -y ca-certificates curl gnupg lsb-release git unzip nginx certbot python3-certbot-nginx htop

echo "=== 2. Setting up Docker repository ==="
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc

echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(lsb_release -cs) stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

sudo apt-get update -y
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

echo "=== 3. Configuring Docker permissions & directories ==="
sudo usermod -aG docker ubuntu
sudo systemctl enable --now docker

sudo mkdir -p /app/crm-backend
sudo chown -R ubuntu:ubuntu /app

echo "=== 4. Verifying Docker & Nginx ==="
sudo docker --version
sudo docker compose version
nginx -v

echo "=== Infrastructure Setup Complete! ==="
