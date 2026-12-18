# Setup guide (Mac, about 30-40 minutes, one time)

You will collect 5 secret values, paste them into GitHub, and run a test.
Keep a notes file open (TextEdit) to paste each value into as you go. Never share these values.

| # | Secret name in GitHub (type exactly) | Where it comes from |
|---|---|---|
| 1 | `GEMINI_API_KEY` | Step 1 |
| 2 | `CLOUDFLARE_ACCOUNT_ID` | Step 2 |
| 3 | `CLOUDFLARE_API_TOKEN` | Step 2 |
| 4 | `FREESOUND_API_KEY` | Step 3 |
| 5 | `YOUTUBE_TOKEN_JSON` | Steps 4 and 5 |

---

## Step 1. Gemini key (the AI writers and directors)

1. Open https://aistudio.google.com/apikey and sign in with your Google account.
2. Accept the terms if asked.
3. Click **Create API key**. If it asks for a project, pick **Create API key in new project**.
4. Copy the key (starts with `AIza...`) into your notes as `GEMINI_API_KEY`.

## Step 2. Cloudflare (free AI images)

1. Sign up at https://dash.cloudflare.com/sign-up and verify your email.
2. **Account ID**: in the dashboard, open **Workers AI** in the left menu (under *AI* or
   *Compute (Workers)*). Choose **Use REST API**. The page shows your **Account ID**.
   Copy it into your notes as `CLOUDFLARE_ACCOUNT_ID`.
3. **API token**: on that same page, click **Create a Workers AI API Token**, keep the default
   permissions, then **Create API Token**. Copy the token (shown only once) into your notes as
   `CLOUDFLARE_API_TOKEN`.
   - If you don't see that button: top-right profile icon -> **My Profile** -> **API Tokens** ->
     **Create Token** -> use the **Workers AI** template -> **Continue to summary** -> **Create Token**.

## Step 3. Freesound (free music and sound effects)

1. Create an account at https://freesound.org/home/register/ and confirm your email.
2. Open https://freesound.org/apiv2/apply/ and fill the short form
   (name: `Horror Studio`, description: `Personal video sound design`, accept the terms).
3. After submitting, the page lists your new credential. Copy the value labelled
   **Client secret/Api key** into your notes as `FREESOUND_API_KEY`.

## Step 4. YouTube permission file (Google Cloud)

Use the Google account that owns your YouTube channel.

1. Open https://console.cloud.google.com, click the project picker at the top -> **New project**,
   name it `horror-studio`, click **Create**, then make sure it is selected at the top.
2. Turn on the YouTube API: open
   https://console.cloud.google.com/apis/library/youtube.googleapis.com and click **Enable**.
3. Set up the consent screen: open https://console.cloud.google.com/auth/overview and click
   **Get started**.
   - App name `Horror Studio`, your email as support email, **Next**.
   - Audience: **External**, **Next**. Contact email: yours. Agree, **Create**.
4. Publish the app so your sign-in doesn't expire after 7 days: go to **Audience** in the left
   menu and click **Publish app** -> **Confirm**. (Google shows "unverified app" later. That's
   expected for a personal tool.)
5. Create the client: go to **Clients** in the left menu -> **Create client**.
   - Application type: **Desktop app**, name `horror-studio`, **Create**.
   - Click **Download JSON**. It lands in your Downloads folder as `client_secret_....json`.

## Step 5. Sign in to YouTube once from your Mac

Open the **Terminal** app (Cmd+Space, type Terminal) and paste these lines one block at a time.

```bash
# get the code (if git asks to install developer tools, click Install, then run this again)
cd ~/Desktop
git clone https://github.com/AbhishekShinde81/youtubeHorrorStories_2.git
cd youtubeHorrorStories_2

# set up Python for this folder
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# move the downloaded Google file into the folder with the right name
mv ~/Downloads/client_secret_*.json client_secret.json

# sign in
python -m studio.publish.youtube --authorize
```

A browser opens:
1. Pick the Google account that owns your channel (and the channel itself, if asked).
2. On "Google hasn't verified this app", click **Advanced** -> **Go to Horror Studio (unsafe)**.
   It's your own app.
3. Tick every permission box and click **Continue**.
4. The Terminal prints `Saved .../token.json`.

Copy the file's contents to your clipboard:

```bash
pbcopy < token.json
```

Paste it into your notes as `YOUTUBE_TOKEN_JSON` (it's one long line starting with `{`).
`token.json` and `client_secret.json` stay on your Mac. They are git-ignored, so don't upload them.

Also verify your channel at https://www.youtube.com/verify (phone code). Without it YouTube
refuses custom thumbnails and videos over 15 minutes.

## Step 6. Add the 5 secrets to GitHub

1. Open https://github.com/AbhishekShinde81/youtubeHorrorStories_2/settings/secrets/actions
2. For each row of the table at the top: click **New repository secret**, type the **Name**
   exactly, paste the value into **Secret**, click **Add secret**.
3. You should end with 5 secrets listed.

## Step 7. First test run (no upload)

1. Open https://github.com/AbhishekShinde81/youtubeHorrorStories_2/actions
2. If GitHub asks, click **I understand my workflows, go ahead and enable them**.
3. Click **Produce horror episode** on the left -> **Run workflow** (right side).
4. Leave **Ignore the cadence** ticked, **untick Upload to YouTube**, click the green **Run workflow**.
5. Wait. A 4-minute episode takes roughly 30-60 minutes. Click the run to watch the log.
6. When it shows a green tick, scroll to the bottom of the run page -> **Artifacts** ->
   download `episode-N`. Unzip it: you'll find `final.mp4`, `thumbnail.jpg`, the storyboard
   pages and a character card per character.

If it shows a red cross, open the failed step, copy the last ~30 lines of the log, and send them
to Claude.

## Step 8. Go live

- Happy with the test? Run the workflow again with **Upload to YouTube** ticked.
- From then on it runs by itself every morning at 07:00 UTC (12:30 PM IST) and posts every other
  day. Videos are scheduled to go public at 14:00 UTC (7:30 PM IST).
- To approve each video yourself first, edit `config.yaml` in GitHub (pencil icon), set
  `publish_mode: "private"`, and commit. Then each video waits in YouTube Studio for you to publish.
- To post daily instead, set `cadence: "daily"`.
