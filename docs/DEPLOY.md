# Deploying to Google Cloud Run

Cloud Run runs the Docker image as a serverless service: HTTPS URL, scales to zero when idle,
and the always-free tier easily covers a portfolio demo.

The Groq API key is stored in **Secret Manager**, never in the image or the repo.

## One-time setup

1. Create a Google Cloud account and start the free trial at https://cloud.google.com/free
   (Google verifies a card; you are not charged unless you upgrade to a paid account).
2. Install the gcloud CLI: https://cloud.google.com/sdk/docs/install, then:

```powershell
gcloud init                                   # log in, create/select a project
gcloud config set run/region asia-south1      # Mumbai: closest region to Pakistan
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com
```

3. Store your Groq key as a secret (paste the key, press Enter, then Ctrl+Z and Enter on Windows,
   or Ctrl+D on macOS/Linux):

```powershell
gcloud secrets create groq-api-key --data-file=-
```

4. Let Cloud Run's service account read the secret. Find your project number with
   `gcloud projects describe <PROJECT_ID> --format="value(projectNumber)"`, then:

```powershell
gcloud secrets add-iam-policy-binding groq-api-key `
  --member="serviceAccount:<PROJECT_NUMBER>-compute@developer.gserviceaccount.com" `
  --role="roles/secretmanager.secretAccessor"
```

## Deploy (and every redeploy)

From the project folder:

```powershell
gcloud run deploy receptionist-agent `
  --source . `
  --allow-unauthenticated `
  --max-instances 1 `
  --memory 512Mi `
  --set-secrets "OPENAI_API_KEY=groq-api-key:latest" `
  --set-env-vars "OPENAI_BASE_URL=https://api.groq.com/openai/v1,OPENAI_MODEL=openai/gpt-oss-120b,RATE_LIMIT_PER_MINUTE=20"
```

(On macOS/Linux replace the backtick line continuations with `\`.)

`--source .` builds the Dockerfile with Cloud Build and deploys it. The command prints the
service URL at the end. Open it to use the chat UI.

## Why these settings

| Setting | Reason |
|---|---|
| `--max-instances 1` | Sessions, bookings and the rate limiter are in memory. One instance keeps them consistent and caps cost. Persistent storage (Supabase) removes this limit. |
| `--set-secrets` | API key comes from Secret Manager at runtime, not from the image or repo. |
| `RATE_LIMIT_PER_MINUTE` | Stops anyone spamming the public demo and burning the LLM quota. |
| `--allow-unauthenticated` | It's a public demo. Drop this flag to require Google sign-in. |

## Known limitation of the demo

Cloud Run scales to zero when idle, which restarts the container and clears in-memory
bookings and conversations. That's expected until persistent storage is added.

## Check it

```powershell
curl https://<your-service-url>/health          # {"status":"ok"}
gcloud run services logs read receptionist-agent --limit 50
```
