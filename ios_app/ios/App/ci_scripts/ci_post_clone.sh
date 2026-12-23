#!/bin/bash
set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
export HOMEBREW_NO_AUTO_UPDATE=1

echo "=== KampusEvim Xcode Cloud: Node.js & Capacitor iOS hazirlaniyor ==="

NEED_NODE=1
if command -v node >/dev/null 2>&1; then
  NODE_MAJOR=$(node -v | sed 's/^v//' | cut -d. -f1)
  if [ "${NODE_MAJOR:-0}" -ge 24 ]; then
    NEED_NODE=0
  fi
fi

if [ "$NEED_NODE" -eq 1 ]; then
  echo "Node.js >= 24 kuruluyor (Homebrew)..."
  brew install node || brew upgrade node
fi

echo "Node: $(node -v) | npm: $(npm -v)"

cd "$CI_PRIMARY_REPOSITORY_PATH/ios_app"
npm ci
npx cap sync ios

echo "=== KampusEvim Capacitor iOS basariyla senkronize edildi! ==="
