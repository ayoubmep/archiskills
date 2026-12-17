# ArchiSkills

The best free, open-source agent skills for your CAD and BIM apps, picked from GitHub every week and installed in one command, only for the apps you actually have.

Skills are ready-made instructions that teach an AI agent (Claude Code, Cherry Studio, Codex, Cursor, Gemini CLI...) how to work in an app. Without them, the agent works out the app's API from scratch each time, which is slower, costs more tokens and goes wrong more often.

**Windows** (PowerShell):

```powershell
irm https://raw.githubusercontent.com/ayoubmep/archiskills/main/install.ps1 | iex
```

**macOS / Linux**:

```sh
curl -fsSL https://raw.githubusercontent.com/ayoubmep/archiskills/main/install.sh | sh
```

## What it does

1. **Finds your apps.** It looks for the 28 apps [OmniBridge](https://github.com/ayoubmep/omnibridge-mcp) connects to: Revit, AutoCAD, Archicad, Blender, Rhino, SketchUp, SOLIDWORKS, 3ds Max, FreeCAD, Tekla and more.
2. **Finds your AI agents.** Claude Code, Cherry Studio, Codex, Cursor, Gemini CLI, GitHub Copilot, OpenCode, Windsurf.
3. **Asks you first.** It lists the skills it would install, with their author, licence, stars and last update, and waits for your yes.
4. **Installs from the author's repo.** Each skill is downloaded from its own GitHub repo at the exact commit listed in the catalogue, its fingerprint is checked, and it is copied into each agent's skills folder.

On Windows it then offers a weekly check: every Monday a window shows the new picks and asks before changing anything (`-Schedule` to turn it on later, `-Unschedule` to turn it off). Or run it again with `-Update` (Windows) or `--update` (Mac/Linux) whenever you want. Skills that dropped out of the catalogue are removed; folders the installer did not create are never touched.

| Option (Windows / Mac) | What it does |
|---|---|
| `-All` / `--all` | install every pick for each app, not only the best one |
| `-Apps revit,blender` / `--apps` | only these apps |
| `-Agents claude-code` / `--agents` | only these agents |
| `-List` / `--list` | show what it found and what it would install, then stop |
| `-Update` / `--update` | refresh to this week's picks |
| `-Schedule` / `-Unschedule` | Windows: turn the Monday check on or off |
| `-Uninstall` / `--uninstall` | remove everything it installed (and the Monday check) |
| `-Yes` / `--yes` | do not ask |
| `-DryRun` / `--dry-run` | download and check everything, change nothing |

Claude Desktop adds skills from its settings, not from a folder: the Windows installer leaves a zip per skill in `%USERPROFILE%\.archiskills\claude-desktop` to upload there.

**This week's picks: [CATALOG.md](CATALOG.md)**

## How skills are ranked

Every Monday a GitHub Action searches GitHub for skill repos for each app, downloads the best candidates, finds their `SKILL.md` files and scores each repo from 0 to 100:

| Part | Weight | What it measures |
|---|---|---|
| Popularity | 35% | stars, on a log scale so one huge repo does not crowd out everything |
| Momentum | 25% | stars gained in the last 30 days, so a new skill people are adopting fast can beat an old one that stalled |
| Freshness | 20% | the last update; the points halve every 6 months without one |
| Feedback | 20% | forks per star, number of contributors, issues opened by people other than the author (real use) and how many of those got closed (an author who fixes problems) |

A skill only counts for an app when it names that app. Repos that mention the app only in a description score lower. A repo stays in the list unless it is beaten by a clear margin, so the picks do not flip every week. The weights and limits are in [apps.toml](apps.toml).

Skills are **not tested by hand**. The ranking reflects what the community uses and maintains, not a review.

## Safety

Agent skills can include scripts that your agent runs on your computer, so:

- **Every pick is pinned to a commit.** If the author changes the repo, nothing changes for you until the next catalogue is reviewed.
- **Fingerprints are checked.** The installer recomputes each skill's hash (the same algorithm as the [skills CLI](https://github.com/vercel-labs/skills) lock file) and skips anything that does not match.
- **Automatic scan.** Skills that pipe downloads into a shell, read SSH keys or browser data, post to webhooks, carry executables or tell the agent to hide things from you are flagged and not installed until a person has read the code.
- **A person merges every update.** The weekly Action only opens a pull request. Nothing reaches the catalogue until it is reviewed and merged.
- **Only open licences are installed.** Repos without a clear licence are listed as links only.

## Credit

Every skill belongs to its author and keeps its own licence. This repo stores no copy of anyone's skill: the installer downloads it from the author's repo. If you like a skill, star the author's repo.

## For skill authors

To be found: put each skill in a folder with a `SKILL.md` (with `name` and `description`), name the app in the skill's name or description, add an open licence, and use the topic `agent-skills`. To be removed or corrected, open an issue.

## Run the ranker yourself

```sh
python3 tools/rank.py --apps revit,blender     # standard library only, Python 3.11+
python3 -m unittest discover -s tests
```

Set `GITHUB_TOKEN` for the full measurements (contributors, recent stars, issues). Without it the ranker uses stars per month of age instead of recent stars.

Manual decisions (pin, ban, add, allow after review) go in [overrides.toml](overrides.toml).

## Licence

The catalogue and tools are MIT. Each skill is under its own author's licence.
