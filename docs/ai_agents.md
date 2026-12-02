# Rapidata in your AI agent

Let your coding agent write the Rapidata integration for you. The official Rapidata skill teaches agents how to use the SDK — create labeling jobs, configure audiences, run benchmarks, and more — so you can just describe what you want in plain English.

## Install

The skill ships inside the SDK, so installing the SDK is all it takes:

```bash
pip install -U rapidata   # or: uv add rapidata
```

When a coding agent imports `rapidata`, the SDK points it at the guide. To read it yourself:

```bash
python -m rapidata skill                # print the guide
python -m rapidata skill comparison     # task guides: comparison, classification, ranking, annotation, benchmarks, audiences, flows, signals, billing, capabilities, settings, reference
```

The guide is versioned with the SDK, so it always describes the version you have installed. It is always read from the SDK and never copied into your project, so it cannot go out of date.

## Logging in

The first `RapidataClient()` on a machine opens a browser login and waits for you. An agent can check and trigger it on its own:

```bash
python -m rapidata status   # is this machine authenticated? (no login started)
python -m rapidata login    # opens the browser and prints the login URL
```

If the browser doesn't open, the agent shows you the printed URL. You log in once; later runs reuse the saved credentials.

## Usage

Just ask naturally:

```
Create a comparison job that evaluates image quality between two models
```

```
Set up a custom audience with 3 qualification examples for prompt adherence
```

To make an agent read the guide before it has imported the SDK, add one line to your project's `AGENTS.md` or `CLAUDE.md`:

```
For Rapidata work, run `python -m rapidata skill` first.
```

## Capabilities

Rapidata enables some features per organization: fewer than 10 responses per datapoint, long video and audio, skipping the explicit-content check, preheating flows and unlisted audiences. `python -m rapidata skill capabilities` reads your organization's capabilities and tells the agent, for each one:

- **Not logged in:** what it does, and to log in to see whether you have it.
- **Not enabled:** what it does, and to contact Rapidata (info@rapidata.ai) to enable it.
- **Enabled:** what it does and how to use it.

## Keeping the skill up to date

The full guide ships inside the SDK, so upgrading the SDK upgrades the guide:

```bash
pip install -U rapidata   # or: uv lock --upgrade-package rapidata
```

Earlier SDK versions could copy the guide into the project with `python -m rapidata skill --install`. That command is gone. If such a copy is still there (`.claude/skills/rapidata/SKILL.md`, `.cursor/rules/rapidata.mdc`, `.codex/skills/rapidata/SKILL.md` or a generated `AGENTS.md`), delete it; the next import by a coding agent says so too.

## Editing the skill

The guide lives in the SDK repository at [`src/rapidata/_skill/`](https://github.com/RapidataAI/rapidata-python-sdk/tree/main/src/rapidata/_skill) and is edited only there. A pull request that changes SDK behaviour updates it in the same change; the `Agent Skill` check asks the reviewer to confirm when it does not.

## The import-time hint

When the SDK is imported by a coding agent (Claude Code, Codex, Cursor, Gemini CLI) that has not read the guide yet, it prints a short pointer to `python -m rapidata skill` on stderr. It shows once per agent session and stops as soon as that session reads the guide. Humans running the SDK directly never see it.

Processes an agent started, such as a dev server or a script, inherit its environment and show the hint too, until the session reads the guide.
