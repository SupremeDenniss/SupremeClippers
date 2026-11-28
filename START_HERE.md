# SupremeClippers — production workflow update

This is an in-place upgrade to the tested ranking version. Stop any running studio instance before extracting. The archive contains only `clipper.py`, `studio.py`, `tests/test_studio.py` and this guide. It preserves your config, Twitch credentials, existing database, virtual environment, and previous tests. The queue schema gains two nullable Instagram fields automatically; back up your database with SQLite's backup API before updating if desired. No additional core dependency or paid service is required.

## Start

From the existing project directory in PowerShell:

```powershell
$zip = "$HOME\Downloads\SupremeClippers_studio_update.zip"
Expand-Archive -LiteralPath $zip -DestinationPath "$PWD" -Force
python -m unittest discover -s tests -v
python studio.py
```

Open http://127.0.0.1:8765/ if the browser does not open. Stop with Ctrl+C. This is a local-only single-user server; do not expose it to the internet. The existing CLI and hourly discovery task continue to work. Optional Whisper is available with `python -m pip install -r requirements-ai.txt` (compatible Python/CTranslate2 build required; CPU first, CUDA optional, no inference tested). You may skip Whisper for the first batch; existing CLI also accepts reviewed SRT captions. The local renderer supports a fit/blur layout, branding and opening text, not face tracking or generated original narration.

## First production batch

1. Refresh discovery and select a candidate. Watch its source and confirm permission for commercial use on each intended platform, including audio and music. Alternatively register other authorized footage with the studio's form. Do not use random third-party content without an appropriate basis.
2. Import a rights-cleared pre-trimmed local MP4 (5–180 seconds) by its path, or use the optional authorized Twitch download. Document the authorization and editorial context. Include substantive original commentary or analysis in the source edit; a text label or automated captions alone does not make a clip original or guarantee monetization.
3. Render a vertical video. Watch it in the browser, then check the review box and approve it locally. Repeat for up to five clips. The batch render button processes up to five already-imported unrendered candidates. A local approval is not publishing consent.
4. Choose a future date (default tomorrow) and click Plan & export. Five Eastern-time slots are available each day. Open `export/YYYY-MM-DD/` for MP4s and the manifest. The manifest now lists YouTube, TikTok and Instagram; if Instagram isn't connected yet, confirm its account before including it. This is a local plan, not a scheduled post. If a partial batch is available, it is fine to start with fewer than five.
5. Ask ChatGPT to import those videos using the vidIQ file picker and attach the manifest; keep the MP4 filenames intact. Confirm platform settings: YouTube privacy; TikTok privacy, comments, music usage and any required disclosure; Instagram disclosures if applicable. The assistant prepares one draft per clip, shows exact destination settings, times and costs, and requests approval before publishing. Local files are not automatically accessible by the connected vidIQ integration. No unsupported public API or browser automation is used.
6. Record actual vidIQ statuses (example only): `python clipper.py record CLIP_ID --post-id POST_ID --youtube scheduled --tiktok scheduled --instagram scheduled`. Optional `--instagram-link` is supported. Use the same post ID on updates. Status entries are manual reports, not independent verification. The studio displays these records. Do not recreate drafts after uncertain transfers or successful publication.

## Optional official Twitch download

The existing app credentials only authorize metadata discovery. The download button additionally requires broadcaster/editor authorization from Twitch and documented permission for reuse. For an editor or broadcaster user token issued to your developer application, add these to your local `.env` (never share tokens or commit them):

```dotenv
TWITCH_EDITOR_TOKEN=your_authorized_user_access_token
TWITCH_EDITOR_ID=authorized_editor_user_id
```

The token must have `editor:manage:clips` or `channel:manage:clips`, and the editor ID must match the token user. It must be authorized for the specific broadcaster. The studio uses Twitch's `GET /helix/clips/downloads` endpoint and stops on denial. The code does not provision OAuth editor authorization or refresh tokens. If you don't have that access, ask the rights holder to supply the clip file and use local import. See https://dev.twitch.tv/docs/api/reference/clips .

## Verification and scope

The original 15 tests plus five new studio tests pass in the Linux build environment. FFmpeg demo and external SRT rendering passed; actual Windows, Twitch editor download, Whisper, and vidIQ publishing still need real-world verification. No actual footage was posted. Exact duplicate detection remains; near-duplicate fingerprinting, intelligent crop/face tracking, advanced AI entertainment scoring, automatic original narration, revenue analytics, and unattended publishing are intentionally not launch requirements and are not implemented. This is a practical local workflow, not a fully unattended clip farm. The unavoidable launch blockers are authorized source footage and approval of the first actual drafts.
