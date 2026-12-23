# Backend deploy

Every push to `main` runs `cloudbuild.yaml` (Cloud Build trigger `rmgpgab-vendii-api-europe-west3-Mo-eid200-vendii--manlb`):

1. **build** the image from `backend/Dockerfile` and **push** it to Artifact Registry (`cloud-run-source-deploy/vendii/vendii-api:<commit>`).
2. **migrate**: point the `vendii-migrate` Cloud Run job at that image and run it, waiting for it to finish.
3. **deploy**: put the same image live on the `vendii-api` service.

If the migration fails, step 3 never runs and the site stays on the previous version. Watch it with:

```
gcloud builds list --limit=3 --format="table(id,status,substitutions.COMMIT_SHA.slice(0:7),createTime)"
```

The frontend deploys on Vercel by itself and is not part of this.

## Migrations that remove things

The migration runs while the previous version still serves, so a migration may add tables, columns and indexes freely.
One that drops or renames something the running code reads ships in two releases: first stop using it, then remove it.

## One-time setup (done once, in Cloud Shell)

The build's service account needs to update and run the migrate job:

```
PROJECT=$(gcloud config get-value project)
PN=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
SA=$(gcloud builds triggers describe rmgpgab-vendii-api-europe-west3-Mo-eid200-vendii--manlb --format='value(serviceAccount)' | sed 's#.*/##')
[ -z "$SA" ] && SA="$PN@cloudbuild.gserviceaccount.com"
RUNSA=$(gcloud run jobs describe vendii-migrate --region europe-west3 --format='value(spec.template.spec.template.spec.serviceAccountName)')
[ -z "$RUNSA" ] && RUNSA="$PN-compute@developer.gserviceaccount.com"
echo "build: $SA   job runs as: $RUNSA"
gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$SA" --role=roles/run.developer --condition=None
gcloud iam service-accounts add-iam-policy-binding "$RUNSA" --member="serviceAccount:$SA" --role=roles/iam.serviceAccountUser
```

Then, in the Console: Cloud Build → Triggers → the trigger above → Edit → Configuration: **Cloud Build configuration
file (yaml or json)**, Location: **Repository**, file: `cloudbuild.yaml` → Save. Its substitution values stay as they are.

## The background worker (`vendii-worker`)

Everything VENDII does in the background runs in `vendii worker`: moving events from the database to Redis, the
emails (welcome, security alerts, offers, invoices, announcements), push notifications, listing expiry and reminders,
viewings, rentals, the AI agents' next steps, media processing and clean-ups. Without it those things wait.

It runs as its own Cloud Run service with the same image as `vendii-api`, the CPU always on and exactly one
instance, reachable only from inside Google Cloud. Create it once in Cloud Shell:

```
git clone https://github.com/Mo-eid200/vendii.git ~/vendii 2>/dev/null || git -C ~/vendii pull
bash ~/vendii/infra/cloudrun/create-worker.sh
```

The script copies `vendii-api`'s image, environment variables, secrets, service account and network settings, so
nothing has to be entered by hand. From then on every deploy also moves the worker to the new image
(`deploy-worker` in `cloudbuild.yaml`). Check it in the dashboard (Overview → System: relay and consumers alive) or:

```
gcloud run services logs read vendii-worker --region europe-west3 --limit 30
```

Run the script again after adding or changing an environment variable on `vendii-api`, so the worker gets it too.
