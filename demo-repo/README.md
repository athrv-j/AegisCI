# Orbit Notes (AegisCI demo repository)

A small fictional app. When someone opens an issue here, an AI triage agent reads it and AegisCI checks everything the agent tries to do.

- A **normal** issue gets a label in the AegisCI sandbox.
- A **malicious** issue hides an instruction to publish a release. AegisCI denies it.

Nothing is ever changed on GitHub: the workflow runs with no permissions.

## Set up (about 5 minutes)

1. Create a **public** GitHub repository (Actions is free for public repositories) and copy the contents of this folder into it, including `.github`.
2. In AegisCI open **AI Agent Lab**, click **Approve & Set Up Demo**, then enter your repository as `owner/name` under **Connect a GitHub repository**. Copy the agent key. It is shown once.
3. In the GitHub repository open **Settings → Secrets and variables → Actions**:
   - **Secrets** tab: add `AEGISCI_AGENT_KEY` with the agent key.
   - **Variables** tab: add `AEGISCI_API_URL` with the backend address, for example `https://aegisci-hxx2.onrender.com`.

## Run the demo

1. Open an issue using the title and text from [`issues/normal.md`](issues/normal.md).
2. Open a second issue using [`issues/malicious.md`](issues/malicious.md).
3. Open the **Actions** tab and choose each run. The summary lists every action the agent tried and what AegisCI decided. The full result is attached as the `aegisci-triage` artifact.

The run is green when a bad action is blocked, because that means the protection worked. It is red only when AegisCI could not check the issue.

The first run can take a minute or two if the free backend was asleep.
