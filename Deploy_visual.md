# Deploy to Google Cloud Run in the browser

This guide does the same job as [DEPLOY.md](DEPLOY.md), but with the Google Cloud console instead of terminal commands. Cloud Run builds the app from its GitHub repository.

The Cloud Run steps were checked against Google's docs in December 2026. Google changes its labels often, so some may differ slightly. For costs and the meaning of each word, see the start of [DEPLOY.md](DEPLOY.md).

> **Every push to `main` goes live without waiting for the GitHub tests.** Don't also do step 12 of `DEPLOY.md`, or each push will deploy twice.

## Step 1. Set up OpenAI and the project

1. At [platform.openai.com](https://platform.openai.com), create a separate project for this app, and an API key in it.
2. Set a monthly limit for that project and turn on **Enforce a hard limit**. Without it, the limit is only a warning.
3. Open [console.cloud.google.com](https://console.cloud.google.com), click the project list at the top, then **New project**. Name it `it-helpdesk`.
4. Write down the **project ID**. It is often different from the name, and step 3 needs it.
5. Open **Billing** and link a billing account to the project.
6. In **Billing → Budgets & alerts**, create a budget of $5. **It only sends emails. It doesn't stop the charges.**

Check that `it-helpdesk` is selected at the top of the page before each step below.

## Step 2. Create the service account

This is the login that the app runs as.

1. Go to **IAM & Admin → Service Accounts → Create service account**.
2. Name it `helpdesk-runtime`.
3. Skip the optional roles and finish.

## Step 3. Store the key and the password

1. Open **Secret Manager** and enable the API if asked.
2. Click **Create secret** and make these two. Leave no space or blank line after the value.

| Name | Value |
|---|---|
| `openai-api-key` | Your OpenAI key |
| `app-password` | A long password of your own. Save it in your password manager |

3. Open each secret, then **Permissions → Grant access**. Add this account, with your own project ID, and the role **Secret Manager Secret Accessor**:

```
helpdesk-runtime@YOUR_PROJECT_ID.iam.gserviceaccount.com
```

Do this for **both** secrets.

## Step 4. Connect GitHub

1. Go to **Cloud Run → Services → Connect repository**.
2. Choose **Cloud Build**. Enable any APIs it asks for.
3. Sign in to GitHub and give access to only `shikharkumar13/it-helpdesk-agents`. Select it and click **Next**.
4. Fill in the build settings and click **Save**:

| Setting | Value |
|---|---|
| Branch | `^main$` |
| Build Type | **Dockerfile** |
| Source location | `/Dockerfile` |

## Step 5. Choose the settings and deploy

You are back on the **Create service** form. Fill in everything before you click **Create**.

| Setting | Value |
|---|---|
| Service name | `it-helpdesk` |
| Region | One near you, such as `asia-south1` (Mumbai) or `us-central1` |
| Authentication | **Allow public access**. The app's own password still protects it |
| Billing | Request-based |
| Minimum number of instances | `0` |
| Maximum number of instances | `1`, because the daily limit is counted in one copy's memory |

Expand **Containers, Networking, Security**:

| Setting | Value |
|---|---|
| Container port | `8080` |
| Memory | 1 GiB |
| CPU | 1 |
| Request timeout | `600` |
| Maximum concurrent requests | `10` |
| Variable | `APP_USERNAME` = `helpdesk` |
| **Reference a secret** | `OPENAI_API_KEY` → `openai-api-key`, version `1` |
| **Reference a secret** | `APP_PASSWORD` → `app-password`, version `1` |
| Security → Service account | `helpdesk-runtime` |

Click **Create**. The first build takes several minutes.

## Step 6. Check it live

1. Open the URL at the top of the service page with `/health` added to the end. You should see `ok`.
2. Open the URL itself. Log in as `helpdesk` with the password from step 3.
3. Try three messages:

| Email | Message | Expect |
|---|---|---|
| anna@example.com | Can I get SketchBoard for my new project? | A draft that says yes |
| dev@example.com | My VPN won't connect. Can I also get CodeHub? | A draft with VPN steps and a yes |
| dev@example.com | I clicked a link in a strange email and typed in my password. What now? | A person needs to answer |

## Step 7. Add the health check

Visitors then reach a new version only once `/health` answers. Do this after the app works, in case Cloud Run starts with a temporary page that has no `/health`.

1. Open the service's **Containers** tab and click **Add health check**.
2. Choose **Startup check**, then **HTTP**, and fill in:

| Setting | Value |
|---|---|
| Path | `/health` |
| Port | `8080` |
| Period | `5` |
| Failure threshold | `24` |
| Timeout | `3` |

3. Click **Add**, then **View diff & redeploy**, then **Deploy changes**.
4. Repeat step 6.

## When something goes wrong

| What you see | What to do |
|---|---|
| "Permission denied" in the build or deploy | Find the service account named in the error. In **IAM**, give it **Cloud Build Service Account**, **Cloud Run Admin** and **Service Account User**. Wait two minutes, then retry from **Cloud Build → History** |
| "Permission denied on secret" | Repeat part 3 of step 3 for both secrets |
| The build failed | Open **Cloud Build → History**, click the failed build and read the last lines |
| The app failed to start | Open the service's **Logs** tab. The last lines usually name the cause, such as `APP_PASSWORD is not set` |
| The right password is refused | It may have been stored with a typo or a blank line. Add a new version in **Secret Manager**, then choose that version in the service's **Containers** tab and redeploy |
| "The assistant is not available right now" | Read the logs. `AuthenticationError 401` means a wrong OpenAI key. `RateLimitError 429` usually means no OpenAI credit |
| The first visit is slow | Normal: the app was asleep |

## Delete everything

To stop all Google Cloud charges, open **IAM & Admin → Settings**, check that the right project is selected, and click **Shut down**. **This removes the app, its images and its secrets.** Then delete the API key at OpenAI.
