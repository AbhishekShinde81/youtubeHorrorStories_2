# Horror Studio

An automated "production unit" that writes, designs, storyboards, narrates, scores, edits and
publishes one horror story video to YouTube every day or every other day, on free tiers only.

Every story gets its own visual theme (realistic cinematic, vintage 70s film, found-footage VHS,
dark 3D cartoon, 2D cartoon, dark anime, graphic novel), its own cast with locked character
sheets and costumes, and its own narrator voice.

## The production unit

| Role | Module | What it does |
|---|---|---|
| Showrunner | `studio/agents/showrunner.py` | Picks today's theme, subgenre, narrator; runs a 5-pitch room and chooses the most viral premise the channel hasn't done |
| Story writer | `studio/agents/writer.py` | Writes a 4-act story for the ear, sized to the target length; revises from review notes |
| Character, costume and production designer | `studio/agents/designer.py` | Production bible: locked look per character, costume phases per act, palettes, props, locations |
| Scene-by-scene director | `studio/agents/director.py` | Shot list (framing, lens, lighting, camera move, SFX, ambience, music mood, key shots) with verbatim narration per shot |
| Hook editor | `studio/agents/director.py` (`hook`) | 3-second cold open: scariest visual, one spoken line, on-screen text, then a loop-opening bridge line |
| Continuity manager | `studio/agents/continuity.py` + vision QA in `studio/render/visuals.py` | Rule checks, an LLM script-supervisor pass that patches costume/time/lighting/prop errors, and an image check of each keyframe against the character sheet (regenerates on mismatch) |
| Review manager | `studio/agents/reviewer.py` | Scores 9 criteria incl. hook, originality, pacing, twist, YouTube policy; sends the story back for revision until it scores 8+ |
| Packaging | `studio/agents/packaging.py` + `studio/render/thumbnail.py` | Title, thumbnail concept and render with bold text, description with chapters, tags, pinned-comment draft |
| Sound | `studio/render/voice.py`, `studio/render/audio.py` | Narration (edge-tts), music bed per mood block, ambience per location, SFX per shot, ducking, -14 LUFS |
| Editor | `studio/render/motion.py`, `studio/render/assemble.py` | Camera moves, flicker, grade and grain per theme, title and end cards, burned captions |
| Publisher | `studio/publish/youtube.py` | Upload with AI-content disclosure, custom thumbnail, scheduled publish time |

Every run also saves a **storyboard** (contact sheets with shot numbers, camera notes and
narration) and a **character card** per character (turnaround, portrait, palette, costume
phases, locked prompt). They come with each run as a downloadable GitHub Actions artifact.

## Cost: $0

| Need | Free service | Limit that matters |
|---|---|---|
| LLM (all agents + vision QA) | Gemini API free tier (`GEMINI_API_KEY`) | Rate limits; a run makes ~60-120 calls, spread out with retries |
| Images | Cloudflare Workers AI free tier, FLUX.1 schnell | 10,000 neurons/day, about 100-130 images/day. A 4-minute episode uses ~50-70 |
| Narration | edge-tts | No key |
| Music, ambience, SFX | Freesound API, CC0 sounds only | Free key |
| Rendering + schedule | GitHub Actions | Free for public repos |
| Upload | YouTube Data API | 10,000 units/day; one upload is ~1,600 |

Optional paid switches (off by default, budget-capped by `motion.max_cost_usd`):
`image.reference_provider: fal` for reference-locked character shots, and
`motion.provider: fal` for real AI motion on key shots.

## Setup (about 30 minutes, once)

Beginner, click-by-click version: [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md).

1. **Gemini key**: [aistudio.google.com](https://aistudio.google.com) → Get API key.
2. **Cloudflare**: free account → Workers AI → copy your Account ID, create an API token with
   the "Workers AI" permission.
3. **Freesound**: free account → [freesound.org/apiv2/apply](https://freesound.org/apiv2/apply/).
4. **YouTube**:
   - In [Google Cloud Console](https://console.cloud.google.com) create a project, enable
     **YouTube Data API v3**, configure the OAuth consent screen (External, add yourself as a
     test user, then **Publish app** so the token doesn't expire after 7 days), create an
     OAuth client of type **Desktop app**, download it as `client_secret.json` into this folder.
   - On your computer: `pip install -r requirements.txt` then
     `python -m studio.publish.youtube --authorize`. Sign in with the channel's account.
   - Verify the channel at [youtube.com/verify](https://www.youtube.com/verify) so custom
     thumbnails and longer videos are allowed.
5. **GitHub secrets** (repo → Settings → Secrets and variables → Actions):
   `GEMINI_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `FREESOUND_API_KEY`,
   `YOUTUBE_TOKEN_JSON` (the whole content of `token.json`).
6. **First run**: Actions → "Produce horror episode" → Run workflow, with *Upload* unticked.
   Download the artifact and watch it. When you're happy, run again with upload ticked.

The schedule then runs by itself at 07:00 UTC, and `config.yaml` decides daily or alternate days
and whether videos go up as **private** (you approve), **scheduled** (auto-public at
`publish_hour_utc`), or **public** immediately.

## Common changes (all in `config.yaml`)

- `channel.format`: `long` (16:9, ~4 min) or `short` (9:16, under 60 s)
- `channel.target_minutes`, `schedule.cadence`, `schedule.publish_mode`
- `styles`: weights for each visual theme
- `subgenres`: story pool
- `voice.narrators`: edge-tts voices the showrunner can cast
- `review.min_score`: how strict the review manager is
- `llm.provider`: `gemini`, `anthropic`, or any OpenAI-compatible API (OpenRouter, Groq)

## Running locally

```
pip install -r requirements.txt          # plus ffmpeg on your PATH
STUDIO_MOCK=1 python -m studio.pipeline --force --no-upload   # offline dry run, placeholder art
python -m studio.pipeline --force --no-upload                 # real run with your keys in env
python -m studio.pipeline --resume output/<run>               # continue a failed run
```

## Honest limits of the free setup

- Scenes are animated stills (camera moves, shake, flicker, grain), not AI video. They look like
  a polished "animated horror story" channel, not live-action footage.
- FLUX schnell has no reference-image input, so faces are kept consistent through locked
  prompts, fixed seeds and vision QA retries. Expect close but not identical faces between shots.
  The `fal` switch fixes this for about $0.04 per image.
- YouTube does not monetise channels it judges "repetitive or template-based" or made mainly to
  shock. The rotation of themes, narrators and subgenres, the review manager, and the
  `private` publish mode (watch before release) are there to keep the channel on the right side
  of that. Keep `contains_synthetic_media: true`.

## Credits and references

Ideas borrowed from open-source projects: [ViMax](https://github.com/HKUDS/ViMax) (agentic
idea-to-video with director/screenwriter/producer roles and candidate selection),
[MovieAgent](https://github.com/showlab/MovieAgent) (multi-agent shot planning), and the
Freesound CC0 approach from the earlier `Short_horror_Stories_GDrive` pipeline.
Fonts: Anton, Bangers, Creepster (SIL OFL), Special Elite (Apache 2.0).
