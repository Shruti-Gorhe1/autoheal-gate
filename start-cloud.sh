#!/usr/bin/env bash
# One-command cloud startup for Linux/macOS.
#
# Usage:
#   cp .env.cloud.example backend/.env.cloud   # fill in every value first
#   ./start-cloud.sh
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"

ENV_FILE="backend/.env.cloud"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "error: $ENV_FILE not found." >&2
  echo "       Run:  cp .env.cloud.example $ENV_FILE" >&2
  echo "       then fill in the values marked REQUIRED before retrying." >&2
  exit 1
fi

if grep -Eq '^(SECRET_KEY|BACKEND_BASE_URL|FRONTEND_BASE_URL)=(|https://your-domain\.com.*|https://api\.your-domain\.com.*)$' "$ENV_FILE"; then
  echo "error: $ENV_FILE still has placeholder values for SECRET_KEY," >&2
  echo "       BACKEND_BASE_URL, or FRONTEND_BASE_URL. Edit the file, then retry." >&2
  exit 1
fi

# docker compose's \${VAR} interpolation inside docker-compose.cloud.yml is
# resolved from the calling shell's environment, not from a service's
# env_file:. Exporting the cloud .env file here (rather than only handing it
# to the backend container) is what makes BACKEND_BASE_URL available for
# that interpolation when building the frontend image.
set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

echo "Starting AutoHeal Gate (cloud stack)..."
docker compose -f docker-compose.cloud.yml up --build -d

echo
echo "Backend:  ${BACKEND_BASE_URL:-http://localhost:8000}"
echo "Frontend: ${FRONTEND_BASE_URL:-http://localhost:5173}"
echo
echo "Logs:    docker compose -f docker-compose.cloud.yml logs -f"
echo "Stop:    docker compose -f docker-compose.cloud.yml down"
