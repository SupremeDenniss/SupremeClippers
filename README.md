# SupremeClippers 0.1.0 — local MVP

Windows-first Python command-line pipeline for IRL and gaming highlights. Discover Twitch clip metadata, score recent moments, ingest rights-cleared video files, render vertical videos, review and plan up to five cross-platform posts per day. The project is **not** a deployed service or an unattended uploader. No accounts, tokens or publishing credentials are included. No content was posted during development.

## 1. Set up on Windows

Extract the ZIP, open PowerShell in the extracted `SupremeClippers` folder, and run:

```powershell
py -3 --version
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
winget install --id Gyan.FFmpeg -e
```

Open a new PowerShell after installing FFmpeg, return to the folder, and verify:

```powershell
ffmpeg -version
ffprobe -version
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe clipper.py demo
```

Use Python 3.11–3.13 for the core. If installing Whisper, Python 3.11 or 3.12 is a conservative choice for binary dependencies. FFmpeg must include libx264, drawtext, and (for captions) libass/subtitles. The demo is a six-second synthetic test pattern with a tone, not real footage, and is blocked from export. Look in `data/rendered`.

For brevity in the remaining commands, set:

```powershell
$py = '.\.venv\Scripts\python.exe'
```

## 2. Connect Twitch discovery (free developer app)

Visit https://dev.twitch.tv/console/apps and register your own application. For a local server-side client use an app/client secret that you keep private. Twitch may require two-factor authentication; follow the developer console's instructions. The client-credentials grant does not use the callback URL; if registration requests one, use an appropriate localhost callback for your application.

```powershell
Copy-Item .env.example .env
notepad .env
```

Fill in `TWITCH_CLIENT_ID` and `TWITCH_CLIENT_SECRET`. Do not send these into chat or commit them to Git. Then:

```powershell
& $py clipper.py discover
& $py clipper.py rank --limit 30
```

Twelve editable streamer login candidates are included in `config.json`. Unresolved logins are reported; the list is not a verified rights whitelist or a live popularity ranking. Discovery retrieves at most two pages per streamer in the last 48 hours and resolves current account IDs using Twitch's users endpoint. Twitch returns view-sorted clips, so this is a bounded sample rather than exhaustive discovery. The ranking combines measured view growth per hour (after two observations at least one minute apart), initial average views/hour, total views, recency and length. It is heuristic, not a prediction of viral success. Exact clip IDs are deduplicated. This version does not monitor Kick or YouTube automatically.

Official API docs: https://dev.twitch.tv/docs/api/reference/clips and https://dev.twitch.tv/docs/authentication/getting-tokens-oauth . Discovery access is not commercial reuse permission. Twitch's official download endpoint requires broadcaster/editor authorization; this version deliberately does not bypass it. Obtain files from rights holders or through an authorized acquisition workflow. Also confirm third-party music and other rights. Attribution alone does not grant rights.

## 3. Import, edit, review

For a discovered clip, use the exact ID shown by `rank` (e.g. `twitch:ExampleClipID`). You can also register an authorized file from a different source:

```powershell
& $py clipper.py add manual:001 --streamer CreatorName --category irl --title 'A funny stream moment' --url 'https://example.com/original' --duration 65
& $py clipper.py import manual:001 'C:\path\authorized-clip.mp4' --permission 'Written commercial reuse approval, saved locally, date/reference' --editorial 'Your original analysis or explanation of the moment'
& $py clipper.py render manual:001 --intro 'Short original context'
```

Replace all placeholders with actual details. Source file must be pre-trimmed to 5–180 seconds. The importer stores a copy and rejects identical source bytes across distinct clip IDs. Transcoded or overlapping near-duplicates are not detected yet. Permission and editorial fields are self-attestations, not an independent legal verification. The renderer preserves the whole frame in a vertical canvas with blurred background, adds branding, and optionally burns in your brief opening context. It does not yet select moments from VODs, track faces, create commentary, or mix voiceover. Supply substantive original commentary in the source edit when monetization is a goal; captions, metadata and branding alone do not satisfy originality requirements.

Optional local speech-to-text (downloads model weights on first use; no paid API):

```powershell
& $py -m pip install -r requirements-ai.txt
& $py clipper.py render manual:001 --whisper --device cpu --intro 'Short original context'
# Or use a manually edited SRT file:
& $py clipper.py render manual:001 --captions 'C:\path\captions.srt'
# Render up to five already-imported, rights-documented clips:
& $py clipper.py render-pending --limit 5 --whisper
```

GPU option `--device cuda` requires compatible NVIDIA CUDA/cuDNN runtime libraries and a compatible CTranslate2 build. Start with CPU; GPU and optional Whisper have not been tested here. Review the captions and the actual video, check framing, sound, originality, privacy, music and reuse rights. For longer TikTok rewards eligibility, plan original qualifying videos at least one minute long; eligibility is not guaranteed. Only after viewing the final result:

```powershell
& $py clipper.py approve manual:001 --reviewed
```

This approves the **local asset** for the plan, not public posting. Rerendering invalidates the local approval. Once queued, the file cannot be changed via import/render. Hashes are checked at plan and export. If the plan needs changes, do not send it; queue cancellation/rescheduling commands are future work.

## 4. Plan and export

```powershell
$day = (Get-Date).AddDays(1).ToString('yyyy-MM-dd')
& $py clipper.py plan --date $day
& $py clipper.py export --date $day --out "export\$day"
& $py clipper.py queue
```

Default timezone America/New_York. Slots are 09:00, 12:00, 15:00, 18:00, 21:00. Only future empty slots are selected. Initial full-batch preference is three IRL and two gaming, with a two-clips-per-streamer cap per planning run; shortages can alter the mix. Repeated partial plans may not preserve the same category/streamer quotas across the full day. Approved, non-demo assets only. SQLite unique constraints protect clip IDs, post IDs and planned slots. The export contains MP4s plus `manifest.json`, listing exact times with offsets, account labels, titles, captions, sources and checksums. **A local plan is not a scheduled post.**

## 5. Publish through the connected vidIQ accounts

Confirmed accounts in this conversation: YouTube `@supremeclipperss`, TikTok display name `SupremeClips`. The local program does not receive the OAuth credentials held by ChatGPT/vidIQ, and does not call an invented vidIQ API. The handoff is deliberately explicit:

1. Upload the manifest to ChatGPT and request preparation of the batch through vidIQ. Supply the corresponding approved MP4s via vidIQ's supported video file upload/picker (not a local path or an invented public link).
2. Confirm YouTube privacy, TikTok privacy/comments and music-usage confirmation, any required disclosures, and the intended accounts. Do not set music consent on someone else's behalf. These settings are intentionally null in the manifest.
3. The connected integration imports media, creates one draft per clip for both destinations, validates times/pacing, and shows the exact drafts, settings and cost. Explicitly approve the drafts before publication. Respect provider limits, even if fewer than five daily posts are allowed.
4. After vidIQ reports a result, record it using the returned post ID and statuses (example values only):

```powershell
& $py clipper.py record manual:001 --post-id 'actual-post-id' --youtube scheduled --tiktok scheduled
```

Use the same post ID for updates; do not retry successful destinations. `record` records external status you supply, not a live status check. Optional `--youtube-link` and `--tiktok-link` can save actual delivered URLs. Once recorded, an item is no longer exported as a new planned draft. Review the existing vidIQ post on failure rather than creating a duplicate. Scheduled is not the same as live. The local package does not create vidIQ drafts itself. vidIQ publishing and media transfer availability/limits depend on the connected service; confirm any quoted costs before approval.

## 6. Automate discovery using Task Scheduler

Run manually once before scheduling. From PowerShell:

```powershell
$script = (Resolve-Path .\scripts\discover.ps1).Path
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy RemoteSigned -File `"$script`""
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Hours 1) -RepetitionDuration (New-TimeSpan -Days 365)
Register-ScheduledTask -TaskName 'SupremeClippers Discovery' -Action $action -Trigger $trigger -Description 'Refresh Twitch candidate metadata hourly'
```

This creates only a discovery task on your own PC, and requires your local action. The PC must be running, credentials must be valid, and downloaded scripts may need to be unblocked individually after inspecting them. Use Task Scheduler to review failures and change or disable the task. The script will not upload or publish. The initial version has no dashboard, automatic authorized download, unattended publishing integration, near-duplicate video fingerprinting, or analytics feedback. These are candidates for the next phase.

## Validation

Nine unit tests passed in the build environment (Python 3.13, Linux), plus an actual FFmpeg H.264 1080×1920 render of a generated test pattern. No live Twitch credentials, Windows installation, Whisper inference or real publishing were tested. Core processing can operate without any paid services; disk, network and optional vidIQ charges are separate.
