#!/usr/bin/env bash
# The end-to-end proof, written as a story a person can follow on a terminal.
#
# CI runs it on a throwaway kind cluster that already has Argo CD, and records the terminal
# (scripts/record_e2e.sh). It can also be run by hand against any such cluster:
#
#   REPO_URL=https://github.com/OWNER/REPO.git REVISION=<commit sha> bash scripts/e2e.sh
#
# Stages: 1 apply the root Application, 2 wait for Synced and Healthy, 3 call each environment,
# 4 undo manual changes (self-heal), 5 push a change to Git and watch it reach the cluster.
#
# Needs: kubectl (cluster-admin), python with PyYAML, git, curl, docker (stage 5 asks it for the
# address of the host as seen from kind). Environment: REPO_URL and REVISION (required), PACE
# (seconds to hold on each result, for the recording), SIGNALS (folder where "healthy" is
# touched once both environments are up, so the recorder can switch screens).
set -euo pipefail

: "${REPO_URL:?REPO_URL is required}"
: "${REVISION:?REVISION is required}"
PACE="${PACE:-0}"
ARGOCD_NAMESPACE=argocd
SERVER_PID=""
PORT_FORWARDS=()
WORK=""

cleanup() {
  local pid
  for pid in "${PORT_FORWARDS[@]}" ${SERVER_PID:+"$SERVER_PID"}; do
    kill "$pid" 2> /dev/null || true
  done
  if [[ -n "$WORK" ]]; then
    rm -rf "$WORK"
  fi
}
trap cleanup EXIT

heading() {
  # Recording: each stage starts on a clean screen, so a still frame shows one stage.
  if [[ "$PACE" != "0" ]]; then
    printf '\033[H\033[2J'
  fi
  printf '\n\033[1;36m== %s\033[0m\n' "$*"
}
note() { printf '\033[2m%s\033[0m\n' "$*"; }
shown() { printf '\033[1;32m$\033[0m %s\n' "$*"; }
hold() { sleep "$PACE"; }
fail() {
  printf '\033[1;31mFAILED: %s\033[0m\n' "$*"
  echo "::error::$*"
  exit 1
}

app_field() { kubectl --namespace "$ARGOCD_NAMESPACE" get application "$1" --output "jsonpath={.status.$2}" 2> /dev/null || true; }

applications_table() {
  kubectl --namespace "$ARGOCD_NAMESPACE" get applications \
    --output 'custom-columns=APPLICATION:.metadata.name,SYNC:.status.sync.status,HEALTH:.status.health.status,REVISION:.status.sync.revision' \
    2> /dev/null | sed -E 's/([0-9a-f]{7})[0-9a-f]{33}/\1/'
}

# wait_until_ready REVISION APP...: every APP Synced, Healthy and on REVISION. The root
# Application being Healthy proves nothing about its children, so each one is read on its own.
wait_until_ready() {
  local revision="$1" shown_table="" table="" app ready
  shift
  local deadline=$((SECONDS + 600))
  while ((SECONDS < deadline)); do
    table="$(applications_table)"
    if [[ -n "$table" && "$table" != "$shown_table" ]]; then
      printf '%s\n\n' "$table"
      shown_table="$table"
    fi
    ready=1
    for app in "$@"; do
      [[ "$(app_field "$app" sync.status)" == "Synced" ]] || ready=0
      [[ "$(app_field "$app" health.status)" == "Healthy" ]] || ready=0
      [[ "$(app_field "$app" sync.revision)" == "$revision" ]] || ready=0
    done
    if ((ready)); then
      return 0
    fi
    sleep 3
  done
  applications_table
  fail "not Synced, Healthy and on ${revision:0:7} in time: $*"
}

# wait_for DESCRIPTION COMMAND...: poll until COMMAND succeeds (up to 3 minutes).
wait_for() {
  local description="$1" deadline=$((SECONDS + 180))
  shift
  while ((SECONDS < deadline)); do
    if "$@" > /dev/null 2>&1; then
      return 0
    fi
    sleep 2
  done
  fail "$description did not happen in time"
}

# call_api ENVIRONMENT PORT: ask the service through a port-forward and check who answered.
call_api() {
  local environment="$1" port="$2" body="" forward=""
  kubectl --namespace "sample-api-$environment" port-forward service/sample-api "$port:80" > /dev/null 2>&1 &
  forward=$!
  PORT_FORWARDS+=("$forward")
  wait_for "the $environment service answering on /readyz" curl --fail --silent "http://127.0.0.1:$port/readyz"
  shown "curl localhost:$port/readyz    # sample-api-$environment"
  curl --fail --silent --show-error "http://127.0.0.1:$port/readyz"
  echo
  shown "curl localhost:$port/"
  body="$(curl --fail --silent --show-error "http://127.0.0.1:$port/")"
  echo "$body"
  echo "$body" | python -c 'import json, sys; body = json.load(sys.stdin); assert body["environment"] == sys.argv[1], body' "$environment" \
    || fail "$environment answered as the wrong environment"
  kill "$forward" 2> /dev/null || true
}

replicas_of() { kubectl --namespace "$1" get deployment sample-api --output 'jsonpath={.spec.replicas}'; }
replicas_are() { [[ "$(replicas_of "$1")" == "$2" ]]; }
ready_replicas_are() { [[ "$(kubectl --namespace "$1" get deployment sample-api --output 'jsonpath={.status.readyReplicas}')" == "$2" ]]; }

# --- 1 ------------------------------------------------------------------------------------
heading "1. Apply the root Application: the only manifest applied by hand"
note "It points Argo CD at this repository and commit (${REVISION:0:7}). Nothing else is applied."
shown "python scripts/render_root.py --repo-url <repository> --revision ${REVISION:0:7} | kubectl apply -f -"
python scripts/render_root.py --repo-url "$REPO_URL" --revision "$REVISION" | kubectl apply --filename -
hold

# --- 2 ------------------------------------------------------------------------------------
heading "2. Argo CD creates the project and one Application per environment, and syncs them"
wait_until_ready "$REVISION" sample-api-dev sample-api-prod
if [[ -n "${SIGNALS:-}" ]]; then
  mkdir -p "$SIGNALS"
  touch "$SIGNALS/healthy"
fi
shown "kubectl get pods --namespace sample-api-dev; kubectl get pods --namespace sample-api-prod"
kubectl --namespace sample-api-dev get pods
kubectl --namespace sample-api-prod get pods
hold

# --- 3 ------------------------------------------------------------------------------------
heading "3. Each environment answers, and says which one it is"
call_api dev 8081
call_api prod 8082
hold

# --- 4 ------------------------------------------------------------------------------------
heading "4. Someone changes the cluster by hand: Argo CD puts it back (selfHeal)"
shown "kubectl --namespace sample-api-dev delete service sample-api"
kubectl --namespace sample-api-dev delete service sample-api
wait_for "the Service coming back" kubectl --namespace sample-api-dev get service sample-api
echo "service/sample-api restored by Argo CD"

expected="$(replicas_of sample-api-prod)"
shown "kubectl --namespace sample-api-prod scale deployment/sample-api --replicas=5"
kubectl --namespace sample-api-prod scale deployment/sample-api --replicas=5
wait_for "prod going back to $expected replicas" replicas_are sample-api-prod "$expected"
echo "deployment/sample-api is back to $expected replicas, as Git says"
wait_until_ready "$REVISION" sample-api-dev sample-api-prod
hold

# --- 5 ------------------------------------------------------------------------------------
heading "5. A change in Git reaches the cluster: nothing is applied by hand"
note "A small Git server on this machine stands in for the repository, so a commit can be made."
WORK="$(mktemp -d)"
git init --quiet --bare --initial-branch=main "$WORK/server/gitops.git"
mkdir "$WORK/clone"
git archive HEAD | tar --extract --directory "$WORK/clone"
clone() { git -C "$WORK/clone" -c user.name=demo -c user.email=demo@example.invalid "$@"; }
clone init --quiet --initial-branch=main
clone add --all
clone commit --quiet --message "Copy of ${REVISION:0:7}"
clone push --quiet "$WORK/server/gitops.git" main
python scripts/git_http_server.py "$WORK/server" --port 8099 > /dev/null 2>&1 &
SERVER_PID=$!
wait_for "the Git server answering" git ls-remote "http://127.0.0.1:8099/gitops.git"

host="$(docker network inspect kind --format '{{range .IPAM.Config}}{{println .Gateway}}{{end}}' | grep -E '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$' | head -n 1)"
local_url="http://$host:8099/gitops.git"
local_revision="$(clone rev-parse HEAD)"
note "Same manifest, new address: Argo CD now follows the branch main of that server."
shown "python scripts/render_root.py --repo-url <git server> --revision main | kubectl apply -f -"
python scripts/render_root.py --repo-url "$local_url" --revision main | kubectl apply --filename -
wait_until_ready "$local_revision" sample-api-dev sample-api-prod

shown "sed -i 's/replicaCount: 2/replicaCount: 3/' environments/prod/values.yaml && git commit && git push"
sed -i 's/^replicaCount: 2$/replicaCount: 3/' "$WORK/clone/environments/prod/values.yaml"
clone commit --quiet --all --message "Scale prod to three replicas"
clone push --quiet "$WORK/server/gitops.git" main
new_revision="$(clone rev-parse HEAD)"
clone --no-pager diff --unified=0 HEAD~1 -- environments/prod/values.yaml | tail -n +5

note "Argo CD is told to look now, as a webhook would; nothing else is touched."
shown "kubectl annotate application sample-api-prod argocd.argoproj.io/refresh=hard"
kubectl --namespace "$ARGOCD_NAMESPACE" annotate application sample-api-prod argocd.argoproj.io/refresh=hard --overwrite
wait_for "prod running 3 ready replicas" ready_replicas_are sample-api-prod 3
wait_until_ready "$new_revision" sample-api-prod
shown "kubectl --namespace sample-api-prod get deployment sample-api"
kubectl --namespace sample-api-prod get deployment sample-api
hold

heading "Done: deployed from Git, Healthy in dev and prod, drift undone, a Git change applied"
applications_table
echo
shown "kubectl get deployments --all-namespaces --selector app.kubernetes.io/name=sample-api"
kubectl get deployments --all-namespaces --selector app.kubernetes.io/name=sample-api
if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
  {
    echo "### Argo CD applications"
    echo '```'
    applications_table
    echo '```'
  } >> "$GITHUB_STEP_SUMMARY"
fi
hold
