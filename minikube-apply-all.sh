#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════
#  InsightForge — One-Click Minikube Deployment Script
#  Usage: chmod +x minikube-apply-all.sh && ./minikube-apply-all.sh
# ═══════════════════════════════════════════════════════════════
set -euo pipefail

# ── Colours ──────────────────────────────────────────────────
TEAL='\033[0;36m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BOLD='\033[1m'
RESET='\033[0m'

log()   { echo -e "${TEAL}[InsightForge]${RESET} $*"; }
ok()    { echo -e "${GREEN}  ✔ $*${RESET}"; }
warn()  { echo -e "${YELLOW}  ⚠ $*${RESET}"; }
error() { echo -e "${RED}  ✖ $*${RESET}" >&2; exit 1; }
banner(){ echo -e "\n${BOLD}${TEAL}═══ $* ═══${RESET}\n"; }

# ── Pre-flight checks ─────────────────────────────────────────
banner "Pre-flight Checks"

command -v minikube &>/dev/null || error "minikube not found. Install: https://minikube.sigs.k8s.io/docs/start/"
command -v kubectl  &>/dev/null || error "kubectl not found. Install: https://kubernetes.io/docs/tasks/tools/"
command -v docker   &>/dev/null || error "Docker not found. Install: https://docs.docker.com/get-docker/"

ok "minikube: $(minikube version --short)"
ok "kubectl:  $(kubectl version --client --short 2>/dev/null | head -1)"
ok "docker:   $(docker --version)"

# ── Start Minikube ────────────────────────────────────────────
banner "Starting Minikube Cluster"

if minikube status | grep -q "Running"; then
    ok "Minikube is already running"
else
    log "Starting Minikube (this may take a minute)…"
    minikube start \
        --cpus=2 \
        --memory=4096 \
        --disk-size=20g \
        --driver=docker \
        --kubernetes-version=stable
    ok "Minikube cluster started"
fi

# Enable required addons
log "Enabling Minikube addons…"
minikube addons enable storage-provisioner 2>/dev/null || true
minikube addons enable default-storageclass 2>/dev/null || true
ok "Addons enabled"

# ── Build Docker Image inside Minikube ────────────────────────
banner "Building Docker Image"

log "Pointing Docker to Minikube's daemon (so image is available in-cluster)…"
eval "$(minikube docker-env)"
ok "Docker env configured for Minikube"

log "Building insightforge:latest image…"
docker build -t insightforge:latest .
ok "Image built: insightforge:latest"

# Reset Docker env (optional — keeps host Docker working normally)
# eval $(minikube docker-env --unset)

# ── Apply Kubernetes Manifests ────────────────────────────────
banner "Applying Kubernetes Manifests"

MANIFESTS=(configmap.yaml pvc.yaml deployment.yaml service.yaml)

for manifest in "${MANIFESTS[@]}"; do
    if [[ -f "$manifest" ]]; then
        log "Applying $manifest…"
        kubectl apply -f "$manifest"
        ok "$manifest applied"
    else
        warn "$manifest not found — skipping"
    fi
done

# ── Wait for Pod to be Ready ──────────────────────────────────
banner "Waiting for Pod to Become Ready"

log "Waiting for deployment rollout (up to 3 min)…"
if kubectl rollout status deployment/insightforge --timeout=180s; then
    ok "Deployment is ready"
else
    warn "Rollout timed out — checking pod status:"
    kubectl get pods -l app=insightforge
    kubectl describe pods -l app=insightforge | tail -30
    error "Deployment failed. Check logs: kubectl logs -l app=insightforge"
fi

# ── Cluster Health Summary ────────────────────────────────────
banner "Cluster Health Summary"

echo ""
log "Nodes:"
kubectl get nodes -o wide
echo ""
log "Pods (insightforge):"
kubectl get pods -l app=insightforge -o wide
echo ""
log "Services:"
kubectl get service insightforge
echo ""
log "PVC:"
kubectl get pvc insightforge-pvc
echo ""

# ── Expose Service & Get URL ──────────────────────────────────
banner "Fetching Dashboard URL"

log "Getting service URL (may open browser automatically)…"
echo ""

SERVICE_URL=$(minikube service insightforge --url --wait=2 2>/dev/null | head -1) || true

if [[ -n "$SERVICE_URL" ]]; then
    DASHBOARD_URL="$SERVICE_URL"
else
    # Fallback: construct URL from minikube IP
    MINIKUBE_IP=$(minikube ip)
    DASHBOARD_URL="http://${MINIKUBE_IP}:30501"
fi

HEALTH_URL="${DASHBOARD_URL%:*}:30501/_stcore/health"

echo -e ""
echo -e "${BOLD}${GREEN}╔══════════════════════════════════════════════════════════╗${RESET}"
echo -e "${BOLD}${GREEN}║          InsightForge Deployment Successful! 🚀           ║${RESET}"
echo -e "${BOLD}${GREEN}╠══════════════════════════════════════════════════════════╣${RESET}"
echo -e "${BOLD}${GREEN}║${RESET}  ${TEAL}Dashboard URL:${RESET}  ${BOLD}${DASHBOARD_URL}${RESET}"
echo -e "${BOLD}${GREEN}║${RESET}  ${TEAL}Health Check:${RESET}   ${BOLD}${HEALTH_URL}${RESET}"
echo -e "${BOLD}${GREEN}╚══════════════════════════════════════════════════════════╝${RESET}"
echo ""

# Test health endpoint
log "Testing health endpoint…"
sleep 3
if curl -sf "${HEALTH_URL}" >/dev/null 2>&1; then
    ok "Health check PASSED: ${HEALTH_URL}"
else
    warn "Health check not yet reachable (app may still be starting). Try again in 30s."
fi

echo ""
log "Useful commands:"
echo "  kubectl logs -f -l app=insightforge          # Stream app logs"
echo "  kubectl exec -it \$(kubectl get pod -l app=insightforge -o name | head -1) -- bash"
echo "  kubectl scale deployment insightforge --replicas=2"
echo "  minikube dashboard                            # Kubernetes UI"
echo "  kubectl delete -f .                           # Tear everything down"
echo ""

# Auto-open in browser if possible
if command -v xdg-open &>/dev/null; then
    xdg-open "$DASHBOARD_URL" 2>/dev/null &
elif command -v open &>/dev/null; then
    open "$DASHBOARD_URL" 2>/dev/null &
fi

ok "Done! Open ${DASHBOARD_URL} in your browser."
