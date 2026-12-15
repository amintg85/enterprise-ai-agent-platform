#!/usr/bin/env bash
# Creates .env from .env.example with freshly generated random secrets. Never overwrites an existing .env.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -f .env ]]; then
  echo ".env already exists; leaving it unchanged."
  exit 0
fi
rand() { openssl rand -hex "$1"; }
sed -e "s/^RELAYOPS_SECRET_KEY=.*/RELAYOPS_SECRET_KEY=$(rand 32)/" \
    -e "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(rand 16)/" \
    -e "s/^REDIS_PASSWORD=.*/REDIS_PASSWORD=$(rand 16)/" \
    .env.example > .env
chmod 600 .env
echo "Created .env with random secrets (mode 600). Add provider API keys there if you want live LLM calls."
