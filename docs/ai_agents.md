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

Rapidata enables some features per organization: fewer than 10 responses per datapoint, long video and audio, skipping the explicit-content check and preheating flows. `python -m rapidata skill capabilities` reads your organization's capabilities and tells the agent, for each one:

- **Not logged in:** what it does, and to log in to see whether you have it.
- **Not enabled:** what it does, and to contact Rapidata (info@rapidata.ai) to enable it.
- **Enabled:** what it does and how to use it.

## Keeping the skill up to date

The full guide ships inside the SDK, so upgrading the SDK upgrades the guide:

```bash
pip install -U rapidata   # or: uv lock --upgrade-package rapidata
```

## Editing the skill

The guide lives in the SDK repository at [`src/rapidata/_skill_src/`](https://github.com/RapidataAI/rapidata-python-sdk/tree/main/src/rapidata/_skill_src) (built into [`src/rapidata/_skill/`](https://github.com/RapidataAI/rapidata-python-sdk/tree/main/src/rapidata/_skill) and `src/rapidata/_skill_mcp/`) and is edited only there. A pull request that changes SDK behaviour updates it in the same change; the `Agent Skill` check asks the reviewer to confirm when it does not.

## Before the first write

When the SDK detects a coding agent, it prints a hint on import. Run `python -m rapidata skill` as a separate command in the same agent session before writing. Review the guide and adjust your script before retrying. Printing only a task guide such as `skill flows` leaves writes blocked.

Until then the SDK raises `RapidataAgentGuideRequired` before sending a write request. Reads and authentication remain available. Scripts and servers that inherit the agent environment share the same check. Without a session ID, the SDK shares the existing anonymous read marker for 12 hours. A process that has passed the check keeps writing for as long as it runs, also after the marker has expired.
