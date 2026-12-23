#!/usr/bin/env bash
# Create (or bring up to date) the vendii-worker Cloud Run service. Run it once in Cloud Shell, from anywhere:
#
#   bash create-worker.sh
#
# The worker is everything VENDII does in the background: it moves events from the database to Redis, sends the
# emails (welcome, security alerts, offers, invoices, announcements), push notifications, listing expiry and
# reminders, viewings, rentals, the AI agents' next steps, media processing and the periodic clean-ups.
#
# It copies vendii-api exactly (image, environment variables, secrets, service account, VPC and Cloud SQL settings,
# memory and CPU), then runs `vendii worker` instead of the web server, with the CPU always on and exactly one
# instance, reachable only from inside Google Cloud. After this, every deploy (cloudbuild.yaml) updates it too.
set -euo pipefail

REGION="${REGION:-europe-west3}"
API="${API:-vendii-api}"
WORKER="${WORKER:-vendii-worker}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

echo "Reading $API in $REGION…"
gcloud run services describe "$API" --region "$REGION" --format json > "$work/api.json"

python3 - "$work/api.json" "$work/worker.json" "$WORKER" <<'PY'
import json
import sys

src, dst, name = sys.argv[1], sys.argv[2], sys.argv[3]
svc = json.load(open(src))
meta = svc["metadata"]
keep = {k: meta[k] for k in ("namespace", "labels") if k in meta}
# Service-level annotations are mostly read-only bookkeeping (creator, urls, ingress-status…): start clean.
annotations = {"run.googleapis.com/ingress": "internal"}  # nobody outside Google Cloud can reach it
stage = (meta.get("annotations") or {}).get("run.googleapis.com/launch-stage")
if stage:
    annotations["run.googleapis.com/launch-stage"] = stage
keep["annotations"] = annotations
keep["name"] = name
(keep.get("labels") or {}).pop("cloud.googleapis.com/location", None)

tpl = svc["spec"]["template"]
tmeta = tpl.setdefault("metadata", {})
tmeta.pop("name", None)                                  # Cloud Run names the revision
ta = tmeta.setdefault("annotations", {})
ta["autoscaling.knative.dev/minScale"] = "1"             # always one running…
ta["autoscaling.knative.dev/maxScale"] = "1"             # …and only one
ta["run.googleapis.com/cpu-throttling"] = "false"        # CPU on between requests: it works without any
spec = tpl["spec"]
spec["containerConcurrency"] = spec.get("containerConcurrency") or 80
c = spec["containers"][0]
c["command"] = ["vendii"]
c["args"] = ["worker"]
env = [e for e in c.get("env", []) if e.get("name") != "VENDII_EMBEDDED_WORKER"]
env.append({"name": "VENDII_EMBEDDED_WORKER", "value": "false"})
c["env"] = env
for probe in ("livenessProbe",):                         # the worker answers any path on $PORT; keep it simple
    c.pop(probe, None)

out = {"apiVersion": svc["apiVersion"], "kind": svc["kind"], "metadata": keep,
       "spec": {"template": tpl, "traffic": [{"latestRevision": True, "percent": 100}]}}
json.dump(out, open(dst, "w"), indent=2)
print("image:", c.get("image"))
print("env vars copied:", len(env) - 1)
PY

echo "Deploying $WORKER…"
gcloud run services replace "$work/worker.json" --region "$REGION" --quiet

embedded="$(python3 -c 'import json,sys; c=json.load(open(sys.argv[1]))["spec"]["template"]["spec"]["containers"][0]; print(next((e.get("value","") for e in c.get("env",[]) if e.get("name")=="VENDII_EMBEDDED_WORKER"),""))' "$work/api.json")"
echo
echo "Done: $WORKER runs \`vendii worker\` with the CPU always on, 1 instance."
if [ "${embedded,,}" = "true" ]; then
  echo "Note: $API also has VENDII_EMBEDDED_WORKER=true. That is safe (the loops share the work), but now that the"
  echo "worker has its own service you can turn it off on $API with:"
  echo "  gcloud run services update $API --region $REGION --update-env-vars VENDII_EMBEDDED_WORKER=false"
fi
echo "Check it in the dashboard (Overview → System), or:"
echo "  gcloud run services logs read $WORKER --region $REGION --limit 30"
