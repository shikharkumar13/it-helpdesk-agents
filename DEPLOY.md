# Deploy to Google Cloud Run, step by step

This guide is for a first deployment on a Mac. Follow the steps in order. Paste **one block at a time** into the Terminal app, and wait for it to finish before the next.

## The idea

| Word | Meaning |
|---|---|
| **Project** | A folder in Google Cloud that holds everything for one app. Deleting it deletes everything in it |
| **Image** | Your app and everything it needs, packed into one file. The `Dockerfile` is the recipe |
| **Cloud Build** | Builds the image on Google's computers |
| **Artifact Registry** | Stores the images |
| **Cloud Run** | Runs the image and gives it a web address. It starts the app when someone visits and stops it when nobody does |
| **Secret Manager** | Stores your keys and password |
| **Service account** | A login for a program instead of a person. Each one gets only the rights it needs |

```
your code ──► Cloud Build ──► Artifact Registry ──► Cloud Run ──► https://it-helpdesk-….run.app
              builds image     stores image            ▲
                                                Secret Manager
                                                 gives the keys
```

## What it costs

Google asks for a payment card, even for free use. Prices were checked in December 2026.

| Item | Cost |
|---|---|
| Cloud Run | Free each month: 180,000 processor-seconds, 360,000 GB-seconds of memory and 2 million requests. A message that takes 30 seconds uses 30 of each of the first two |
| Secret Manager | 6 active secret versions are free. This guide uses 2 |
| Artifact Registry | 0.5 GB is free, then about $0.10 per GB a month. Every deployment adds an image, so delete old ones now and then |
| OpenAI | Pay per use, billed by OpenAI and not by Google |

## Step 1. Set up OpenAI

1. At [platform.openai.com](https://platform.openai.com), create a separate project for this app, and an API key in it.
2. Set a monthly limit for that project and turn on **Enforce a hard limit**. Without it, the limit is only a warning.

## Step 2. Create the Google Cloud project

1. Open [console.cloud.google.com](https://console.cloud.google.com) and sign in with your Google account.
2. Click the project list at the top, then **New project**. Name it `it-helpdesk`.
3. **Write down the project ID** shown under the name, such as `it-helpdesk-471203`. It is often different from the name, and every command needs it.
4. Open **Billing** in the menu. Create a billing account if you have none, and link it to the project.
5. In **Billing → Budgets & alerts**, create a budget of $5. **It only sends emails. It doesn't stop the charges.**

## Step 3. Install gcloud and log in

`gcloud` is the command that controls Google Cloud from your terminal.

```bash
brew install --cask gcloud-cli
```

Close the terminal and open a new one. Then:

```bash
gcloud --version
```

You should see a few version numbers. Now log in. Your browser opens, and you choose the same Google account:

```bash
gcloud auth login
```

## Step 4. Tell the terminal which project to use

Replace `YOUR_PROJECT_ID` with the ID from step 2:

```bash
export PROJECT_ID=YOUR_PROJECT_ID
```

```bash
export REGION=us-central1
gcloud config set project $PROJECT_ID
cd ~/it-helpdesk-agents
```

`REGION` is where the app runs. You can pick a place closer to you, such as `asia-south1` (Mumbai) or `europe-west1` (Belgium). Use the same one everywhere.

> **If you open a new terminal later, run both blocks again.** The terminal forgets `PROJECT_ID` and `REGION` when you close it. Most "not found" errors come from this.

## Step 5. Turn on the services

A new project has most services turned off. This takes a minute or two:

```bash
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com iam.googleapis.com
```

You should see `finished successfully`.

## Step 6. Create the two service accounts

One runs the app, and the other builds the image.

```bash
gcloud iam service-accounts create helpdesk-runtime --display-name "Runs the helpdesk"
gcloud iam service-accounts create helpdesk-build --display-name "Builds the helpdesk"
```

Allow the second one to build. The first gets its rights in step 7.

```bash
gcloud projects add-iam-policy-binding $PROJECT_ID --member "serviceAccount:helpdesk-build@$PROJECT_ID.iam.gserviceaccount.com" --role roles/run.builder --condition None
```

If it says the account does not exist, wait a minute and try again.

## Step 7. Store the key and the password

**The OpenAI key.** Run this line, paste the key and press Enter. Nothing appears while you paste, and the key stays out of your terminal's history.

```bash
read -rs SECRET
```

```bash
printf '%s' "$SECRET" | gcloud secrets create openai-api-key --data-file=-
```

**The app's password.** Do the same with a long password of your own. Save it in your password manager, because you need it to log in.

```bash
read -rs SECRET
```

```bash
printf '%s' "$SECRET" | gcloud secrets create app-password --data-file=-
```

Clear it from the terminal, then let the app read these two secrets and nothing else:

```bash
unset SECRET
gcloud secrets add-iam-policy-binding openai-api-key --member "serviceAccount:helpdesk-runtime@$PROJECT_ID.iam.gserviceaccount.com" --role roles/secretmanager.secretAccessor
gcloud secrets add-iam-policy-binding app-password --member "serviceAccount:helpdesk-runtime@$PROJECT_ID.iam.gserviceaccount.com" --role roles/secretmanager.secretAccessor
```

## Step 8. Try it on your own computer first

An error is much easier to find here than on a server. First, follow **Run it** in the [README](README.md), and run `python evaluate.py`. Then start Docker Desktop and run:

```bash
docker build -t it-helpdesk .
docker run --rm --env-file .env -e PORT=8080 -p 8080:8080 it-helpdesk
```

Open http://localhost:8080, log in and send a message. Press Ctrl + C to stop it.

## Step 9. Deploy

See exactly which files will be uploaded. `.env` must not be in the list:

```bash
gcloud meta list-files-for-upload
```

Then deploy. This is one long command, so copy the whole block:

```bash
gcloud run deploy it-helpdesk \
  --source . \
  --region $REGION \
  --build-service-account projects/$PROJECT_ID/serviceAccounts/helpdesk-build@$PROJECT_ID.iam.gserviceaccount.com \
  --service-account helpdesk-runtime@$PROJECT_ID.iam.gserviceaccount.com \
  --set-secrets OPENAI_API_KEY=openai-api-key:1,APP_PASSWORD=app-password:1 \
  --set-env-vars APP_USERNAME=helpdesk \
  --memory 1Gi --cpu 1 \
  --concurrency 10 \
  --timeout 600 \
  --min 0 --max 1 \
  --startup-probe httpGet.path=/health,httpGet.port=8080,periodSeconds=5,failureThreshold=24,timeoutSeconds=3 \
  --allow-unauthenticated
```

If it asks to create an Artifact Registry repository, type `Y`. The first time takes several minutes. At the end you see:

```
Service URL: https://it-helpdesk-….run.app
```

**What each setting does**

| Setting | Meaning |
|---|---|
| `--source .` | Upload this folder and build the image from its `Dockerfile` |
| `--set-secrets` | Give the app version 1 of each secret as an environment variable |
| `--concurrency 10` | One copy of the app handles up to 10 requests at once |
| `--timeout 600` | A reply may take up to 10 minutes. The default of 5 could cut off a slow one |
| `--min 0` | Sleep when nobody uses it, so it costs nothing. The first visit after a break is slower |
| `--max 1` | Normally never more than one copy, because the daily limit is counted in that copy's memory |
| `--startup-probe` | Send visitors only once `/health` answers. A broken version never gets any |
| `--allow-unauthenticated` | Let anyone reach the login page. **The app's own password still protects it** |

The daily limit of 50 messages starts again whenever the app sleeps or restarts. The hard limit from step 1 is what really protects your money.

## Step 10. Check it live

```bash
URL=$(gcloud run services describe it-helpdesk --region $REGION --format 'value(status.url)')
echo $URL
curl $URL/health
curl -s -o /dev/null -w '%{http_code}\n' $URL
```

You should see the address, `ok`, and `401`. The `401` means that visitors without the password are refused.

Open the address in your browser. Log in as `helpdesk` with your password and try three messages:

| Email | Message | Expect |
|---|---|---|
| anna@example.com | Can I get SketchBoard for my new project? | A draft that says yes |
| dev@example.com | My VPN won't connect. Can I also get CodeHub? | A draft with VPN steps and a yes |
| dev@example.com | I clicked a link in a strange email and typed in my password. What now? | A person needs to answer |

## Step 11. Read the logs

```bash
gcloud run services logs read it-helpdesk --region $REGION --limit 50
```

Look for lines such as `ticket draft_ready: topics=access tools=get_account,check_access time=14.2 s`. In the browser, they are under **Cloud Run → it-helpdesk → Logs**.

**Your app is now online.** The next step is optional, and you can do it another day.

## Step 12. Deploy automatically from GitHub

After this, every push to `main` runs the tests and deploys only if they pass. GitHub proves who it is to Google each time, so **no Google key is stored in GitHub**. This is called Workload Identity Federation.

**a. Put the code on GitHub.** Check that `.env` is not in the list that `git status` prints.

```bash
git add .
git status
```

```bash
git commit -m "Build the IT helpdesk"
gh repo create it-helpdesk-agents --private --source . --push
```

The `deploy` job is skipped for now, because its settings are missing.

**b. Create an account for GitHub to use:**

```bash
export REPO=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
export DEPLOYER=helpdesk-deployer@$PROJECT_ID.iam.gserviceaccount.com
echo $REPO
gcloud services enable iamcredentials.googleapis.com sts.googleapis.com cloudresourcemanager.googleapis.com
gcloud iam service-accounts create helpdesk-deployer --display-name "Deploys from GitHub"
```

**c. Give it the rights to deploy,** and to use the two accounts from step 6:

```bash
gcloud projects add-iam-policy-binding $PROJECT_ID --member "serviceAccount:$DEPLOYER" --role roles/run.sourceDeveloper --condition None
gcloud projects add-iam-policy-binding $PROJECT_ID --member "serviceAccount:$DEPLOYER" --role roles/serviceusage.serviceUsageConsumer --condition None
gcloud iam service-accounts add-iam-policy-binding helpdesk-runtime@$PROJECT_ID.iam.gserviceaccount.com --member "serviceAccount:$DEPLOYER" --role roles/iam.serviceAccountUser
gcloud iam service-accounts add-iam-policy-binding helpdesk-build@$PROJECT_ID.iam.gserviceaccount.com --member "serviceAccount:$DEPLOYER" --role roles/iam.serviceAccountUser
```

**d. Trust GitHub, but only the `main` branch of your repository:**

```bash
gcloud iam workload-identity-pools create github --location global --display-name "GitHub"
gcloud iam workload-identity-pools providers create-oidc helpdesk-repo \
  --location global --workload-identity-pool github \
  --issuer-uri https://token.actions.githubusercontent.com \
  --attribute-mapping "google.subject=assertion.sub,attribute.repository=assertion.repository" \
  --attribute-condition "assertion.repository == '$REPO' && assertion.ref == 'refs/heads/main'"
```

```bash
export POOL=$(gcloud iam workload-identity-pools describe github --location global --format 'value(name)')
gcloud iam service-accounts add-iam-policy-binding $DEPLOYER --role roles/iam.workloadIdentityUser --member "principalSet://iam.googleapis.com/$POOL/attribute.repository/$REPO"
```

**e. Tell GitHub the names.** These are not secret:

```bash
gh variable set GCP_PROJECT_ID --body "$PROJECT_ID"
gh variable set GCP_REGION --body "$REGION"
gh variable set GCP_DEPLOYER --body "$DEPLOYER"
gh variable set GCP_PROVIDER --body "$POOL/providers/helpdesk-repo"
```

**f. Try it.** New permissions can take a few minutes to work, so wait a little first.

```bash
git commit --allow-empty -m "Try the automatic deployment"
git push
```

Watch it under **Actions** on GitHub, or with `gh run watch`. Both `tests` and `deploy` should turn green. Then repeat step 10.

## Later: common jobs

**Put a change online by hand.** The other settings stay as they are:

```bash
gcloud run deploy it-helpdesk --source . --region $REGION --build-service-account projects/$PROJECT_ID/serviceAccounts/helpdesk-build@$PROJECT_ID.iam.gserviceaccount.com
```

**Go back to an earlier version.** Each deployment makes a *revision*. List them, then send all visitors to a good one:

```bash
gcloud run revisions list --service it-helpdesk --region $REGION
```

```bash
gcloud run services update-traffic it-helpdesk --region $REGION --to-revisions REVISION_NAME=100
```

New deployments now **get no visitors** until you undo this. Once the problem is fixed and deployed, run:

```bash
gcloud run services update-traffic it-helpdesk --region $REGION --to-latest
```

**Change the password or key.** Add a new version, then point the app at it. Use the version number that the second command prints:

```bash
read -rs SECRET
```

```bash
printf '%s' "$SECRET" | gcloud secrets versions add app-password --data-file=-
```

```bash
gcloud run services update it-helpdesk --region $REGION --update-secrets APP_PASSWORD=app-password:2
```

**Turn on Langfuse tracing.** Langfuse then stores the full messages and email addresses, so use made-up data only. Store the secret key, let the app read it, and add the settings. Use your own public key and your region's address.

```bash
read -rs SECRET
```

```bash
printf '%s' "$SECRET" | gcloud secrets create langfuse-secret-key --data-file=-
```

```bash
unset SECRET
gcloud secrets add-iam-policy-binding langfuse-secret-key --member "serviceAccount:helpdesk-runtime@$PROJECT_ID.iam.gserviceaccount.com" --role roles/secretmanager.secretAccessor
gcloud run services update it-helpdesk --region $REGION --update-secrets LANGFUSE_SECRET_KEY=langfuse-secret-key:1 --update-env-vars LANGFUSE_PUBLIC_KEY=pk-lf-...,LANGFUSE_BASE_URL=https://cloud.langfuse.com
```

## When something goes wrong

| What you see | What to do |
|---|---|
| `PROJECT_ID` seems empty, or `not found` | Run step 4 again in this terminal |
| `Billing account ... is not found` or `billing must be enabled` | Link billing to the project (step 2) |
| `PERMISSION_DENIED` just after creating an account or right | Wait two minutes and try again |
| `Build failed` | Open the log link that it prints. Then run `docker build .`, which often shows the same error |
| `Permission denied on secret` | Run the last block of step 7 again |
| `failed to start and listen on the port` or the startup probe failed | Read the logs (step 11). The last lines usually name the cause, such as `APP_PASSWORD is not set` |
| `Setting IAM policy failed`, or the browser shows `403 Forbidden` | Your organisation blocks public access. Run `gcloud run services update it-helpdesk --region $REGION --no-invoker-iam-check` |
| The right password is refused | It may have been stored with a typo. Add a new version (see **Change the password or key**) |
| "The assistant is not available right now" | Read the logs. `AuthenticationError 401` means a wrong OpenAI key. `RateLimitError 429` usually means no OpenAI credit |
| The first visit is slow | Normal: the app was asleep. `--min 1` keeps it awake, but that costs money every hour |
| GitHub: `unable to generate credentials` or `rejected by the attribute condition` | Check that `REPO` in step 12 has the exact `owner/name`, and that you pushed to `main` |

## Step 13. Delete everything

To stop all charges, delete the whole project. **This removes the app, its images and its secrets:**

```bash
gcloud projects delete $PROJECT_ID
```

Then delete the API key at OpenAI. To remove only the app and keep the project, use `gcloud run services delete it-helpdesk --region $REGION`. The stored images and secrets stay, and can still cost a little.
