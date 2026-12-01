# Deploying to Azure Container Apps

GitHub Actions builds the Docker image on every push to `main` and publishes it to GitHub
Container Registry (`ghcr.io`). Azure Container Apps runs that image. No Docker is needed on your
machine, and no Azure build service is needed (student subscriptions don't allow ACR Tasks).

## One-time setup

1. **Azure account.** Sign up for Azure for Students at https://azure.microsoft.com/free/students
   with your university email (no credit card), or use any Azure subscription.
2. **Azure CLI.** Install it (Windows: `winget install --exact --id Microsoft.AzureCLI`), then
   close and reopen your terminal.
3. **Sign in and prepare the subscription:**

```powershell
az config set core.enable_broker_on_windows=false   # if `az login` fails on Windows
az login
az extension add --name containerapp --upgrade
az provider register --namespace Microsoft.App --wait
az provider register --namespace Microsoft.OperationalInsights --wait
az group create --name receptionist-rg --location uaenorth
```

Student subscriptions only allow certain regions. List them with
`az policy assignment list --query "[].parameters" --output json` (look for
`listOfAllowedLocations`) and use one of them everywhere `uaenorth` appears.

4. **Publish the image.** Push to `main` (or run **Actions → Publish image → Run workflow**).
   When it finishes, open your GitHub profile → **Packages** → `receptionist-agent` →
   **Package settings** → **Change visibility → Public**, so Azure can pull it without a password.
   The image holds no secrets; the API key is added in Azure below.

## Deploy

Replace `<github-username>` with yours, in lowercase:

```powershell
az containerapp up `
  --name receptionist-agent `
  --resource-group receptionist-rg `
  --location uaenorth `
  --image ghcr.io/<github-username>/receptionist-agent:latest `
  --ingress external `
  --target-port 8080 `
  --env-vars OPENAI_BASE_URL=https://api.groq.com/openai/v1 OPENAI_MODEL=openai/gpt-oss-120b RATE_LIMIT_PER_MINUTE=20
```

## Add the API key as a secret

Keep the key out of the image and out of plain environment variables:

```powershell
az containerapp secret set `
  --name receptionist-agent --resource-group receptionist-rg `
  --secrets groq-key=<YOUR_GROQ_KEY>

az containerapp update `
  --name receptionist-agent --resource-group receptionist-rg `
  --set-env-vars OPENAI_API_KEY=secretref:groq-key `
  --min-replicas 0 --max-replicas 1 `
  --cpu 0.5 --memory 1.0Gi
```

## Get the URL

```powershell
az containerapp show `
  --name receptionist-agent --resource-group receptionist-rg `
  --query properties.configuration.ingress.fqdn --output tsv
```

Open `https://<that address>` for the demo site and `/console` for the agent console.

## Why these settings

| Setting | Reason |
|---|---|
| `--image ghcr.io/...` | The image GitHub Actions built and published; Azure only runs it |
| `--target-port 8080` | The port the container listens on (`PORT` in the Dockerfile) |
| `secretref:groq-key` | The API key is stored as a Container Apps secret, not in the image or repo |
| `--min-replicas 0` | Scales to zero when idle, so it only uses credit while people use it |
| `--max-replicas 1` | Sessions, bookings and rate limits are held in memory on one replica |
| `--cpu 0.5 --memory 1.0Gi` | Enough for the API and the semantic search model |

## Update after code changes

Push to `main` and wait for **Publish image** to finish, then pull the new image:

```powershell
az containerapp update --name receptionist-agent --resource-group receptionist-rg `
  --image ghcr.io/<github-username>/receptionist-agent:latest --revision-suffix v$(Get-Date -Format yyyyMMddHHmm)
```

The secret and scaling settings are kept.

## Check it

```powershell
curl https://<your-address>/health          # {"status":"ok"}
az containerapp logs show --name receptionist-agent --resource-group receptionist-rg --follow
```

## Remove everything

```powershell
az group delete --name receptionist-rg
```
