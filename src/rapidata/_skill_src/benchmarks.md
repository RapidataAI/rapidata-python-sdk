# Benchmarks (Model Ranking Insights): setup and leaderboards

<!-- for: sdk -->
> Part of the Rapidata agent skill: `python -m rapidata skill benchmarks`. The **Task design rules** and **Key Gotchas** in the main guide (`python -m rapidata skill`) apply to everything here.

To compare **two** image or video models once, a template is quicker: `python -m rapidata skill comparison`.

Compare and rank AI models on leaderboards. Supports images, videos, audio, and text. Participants, uploads, prompt metadata and prompt-tag scoping: `python -m rapidata skill benchmark-participants`. Standings, win/loss matrices, voter demographics and vote aggregation: `python -m rapidata skill benchmark-results`.

<!-- for: mcp -->
Compare and rank three or more AI models on leaderboards. Supports images, videos, audio, and text. To compare just **two** models once, use a comparison job instead.

<!-- for: all -->
## Create a benchmark, leaderboards and models

> **The leaderboard question:** one criterion, under 80 characters (task design rule 2). Definitions and edge cases go into answer options, markings in the media or qualification examples, never into the instruction.

<!-- for: sdk -->
```python
# Create benchmark
benchmark = client.mri.create_new_benchmark(
    name="AI Art Competition",
    prompts=["A serene mountain landscape", "A futuristic city"],
    # identifiers=[...],        # Optional: stable ids for each prompt
    # prompt_assets=[["ref1.jpg"], ["ref2.jpg"]],  # Optional: one list of asset URLs/paths per prompt
    #                                              #   (several entries in a list = one multi-asset), or None
    # tags=[...],               # Optional: per-prompt tag lists; entries may be str, Tag, or a mix
    # origins=[...],            # Optional: per-prompt Origin or plain source string
)

# Add prompts later if needed (one or many, matched up by index)
benchmark.add_prompts(
    prompts=["A quiet lake at dawn"],
    identifiers=["dawn_lake"],     # Optional: stable id per prompt
    # prompt_assets=[["ref.jpg"]],  # Optional: one list of asset URLs/paths per prompt (or None)
    # tags=[["landscape"]],        # Optional: list of tag lists, one per prompt (str and/or Tag)
    # origins=["coco"],            # Optional: Origin / source string / None, one per prompt
)

# Replace tags and/or set the origin of an already-registered prompt
benchmark.update_prompt("dawn_lake", tags=["abstract", "surreal"], origin="wikiart")

# Create leaderboard
leaderboard = benchmark.create_leaderboard(
    name="Realism",
    instruction="Which image is more realistic?",
    show_prompt=False,
    show_prompt_asset=False,
    inverse_ranking=False,
    # level_of_detail="high",            # "debug" | "low" | "medium" | "high" | "very high", or a positive int budget
    min_responses_per_matchup=5,         # default 5; never lower it
    # audience_id="...",                 # Optional: id string, RapidataAudience, or RapidataFilteredAudience
    # settings=[...],
    # included_tags=["outdoor"],         # Optional: only collect matchups for prompts carrying one of these tags
    # excluded_tags=["nsfw"],            # Optional: skip prompts carrying any of these tags (always wins)
    # vote_aggregation=VoteAggregation.MAJORITY_VOTE,  # VoteAggregation.MAJORITY_VOTE (default) or ALL_VOTES — how matchup votes are aggregated
    # skip_initial_run=False,            # Leave False unless the user explicitly asks to skip. See "Skipping the initial run" below
)

# Skipping the initial run: the initial run IS the evaluation of the models already in the
# benchmark, so skip_initial_run=True means they are never compared and the leaderboard has
# no standings. Use it only when the user explicitly asks for it, never to save cost or to
# "launch it yourself": skipping marks those models submitted, so a later benchmark.run()
# finds nothing to submit and evaluates nothing. Create-only — not readable back.

# Evaluate a model (creates participant, uploads media, and submits in one step).
# Pair each media item with its prompt via prompts=[...] or identifiers=[...] (one is required).
benchmark.evaluate_model(
    name="MyModel_v2",
    media=["mountain.png", "city.png"],
    prompts=["A serene mountain landscape", "A futuristic city"],
    # identifiers=["mountain", "city"],  # alternative to prompts
    data_type="media",   # "media" (default) or "text"
)

# Or add a model without submitting (for more control). If any sample fails to
# upload, add_model automatically runs a recovery sweep (retry_missing) that diffs
# intended samples against server state and re-uploads only the difference; any
# still-failing samples are logged individually (first 5, then "… and N more") and
# the warning points at participant.retry_missing(...) / participant.missing_counts(...).
participant = benchmark.add_model(
    name="MyModel_v3",
    media=["mountain_v3.png", "city_v3.png"],
    prompts=["A serene mountain landscape", "A futuristic city"],
    data_type="media",
    is_public=True,      # False: only the benchmark's org and staff see it; paired like any other model
    is_candidate=False,  # True: plays the whole field now; later models don't play it until promote()
)
```

```python
# Submit individually or all at once
participant.run()       # Submit one participant (via the batch endpoint as a batch of one).
                        # Submission always completes; if the benchmark has a minimum-samples-per-prompt
                        # gate, any prompt filled below it is logged via logger.warning (advisory, not a rejection).
benchmark.run()         # Submit all SUBMITTABLE participants in a single batch request
                        # (chunked at 100 ids). Batching evaluates them symmetrically as one run —
                        # each model compared against every other and against the already-submitted
                        # field (two candidates never) — rather than as separate per-participant runs.
                        # Participants without samples (CREATED) are skipped and named in a warning.
                        # Emits a single aggregated logger.warning listing any participant that filled a
                        # prompt below the benchmark's minimum-samples-per-prompt gate (advisory; submission still completes).

# Update benchmark configuration (only passed args change; omitted ones keep their stored value)
benchmark.update(
    min_assets_per_prompt=4,      # int >= 2 (bool rejected); ValueError otherwise
)
```
<!-- for: mcp -->
- **Skipping the initial run:** never set `skip_initial_run: true` unless the user explicitly asks for it. The initial run evaluates the models already in the benchmark; skipping marks them submitted without comparing them, so a later run evaluates nothing.
- **Batch submission:** submitting multiple unsubmitted models together evaluates them symmetrically in one run (each model compared against every other and the already-submitted field, while two candidates never play each other).
- **Visibility and candidates:** `is_public: false` limits visibility to the benchmark's organization and staff while still pairing normally; `is_candidate: true` plays the field without later models playing it until promoted.
<!-- for: all -->

## Testing variants against one baseline

<!-- for: sdk -->
Testing several variants of a model against the same baseline? Use **one benchmark** with the baseline in its field and add each variant with `is_candidate=True`: a candidate plays the field only, never another candidate. A new benchmark per variant uploads the baseline again and pays for its votes again. Look for an existing benchmark with `client.mri.find_benchmarks(name=...)` first.

```python
benchmark = client.mri.get_benchmark_by_id("benchmark_id")  # baseline already submitted
variant = benchmark.add_model(name="MyModel 4-step", media=[...], identifiers=[...], is_candidate=True)
variant.run()
# variant.promote()  # only for a variant later models should play
```

Compare each variant with the baseline in `leaderboard.get_win_loss_matrix()`. A different resolution or prompt set is a different baseline: give it its own benchmark.

## Leaderboard configuration

```python
# Update leaderboard config live — every mutable setting goes through update();
# only the arguments passed change, all in one PATCH request.
leaderboard.update(
    name="Realism (Updated)",                        # non-empty str
    level_of_detail="very high",                     # Named level or a positive int response budget
    min_responses_per_matchup=7,                     # 5 or more; the SDK rejects < 3 and bool
    vote_aggregation=VoteAggregation.MAJORITY_VOTE,  # re-counts already-collected responses
)

# Read-only leaderboard properties (mutate via update(), never by assignment —
# assigning to any of these raises AttributeError)
print(leaderboard.name)                     # str
print(leaderboard.level_of_detail)          # Named level or "custom"
print(leaderboard.min_responses_per_matchup)
print(leaderboard.vote_aggregation)  # VoteAggregation.MAJORITY_VOTE / ALL_VOTES / EXPECTED_MAJORITY
print(leaderboard.response_budget)   # Exact budget behind level_of_detail
print(leaderboard.included_tags)     # Copies; empty list when unset. Fixed at creation —
print(leaderboard.excluded_tags)     # create a new leaderboard to re-scope

# Open in browser
benchmark.view()
leaderboard.view()

# Find existing benchmarks
benchmarks = client.mri.find_benchmarks(name="AI Art", amount=10)
benchmark = client.mri.get_benchmark_by_id("benchmark_id")
```
<!-- for: mcp -->
Testing several variants of a model against the same baseline? Use **one benchmark** with the baseline in its field and add each variant with `is_candidate: true`: a candidate plays the field only, never another candidate. A new benchmark per variant uploads the baseline again and pays for its votes again. Check existing benchmarks first, and compare each variant against the baseline in the win/loss matrix. A different resolution or prompt set is a different baseline: give it its own benchmark.
<!-- for: all -->

## Settings to consider here

<!-- for: sdk -->
Check these while writing the job definition; add one only when the case fits. Every setting with its arguments: `python -m rapidata skill settings`.

Pass leaderboard settings as `create_leaderboard(..., settings=[...])`. Video models: `{{setting:play_video_percentage}}` (keep the clips short, task design rule 5). Text models: `{{setting:translate_text_assets}}` for English text, else a filtered audience with `LanguageFilter` as `audience_id` (Key Gotcha 9). Rendered text in images is never translated: give it its own leaderboard on a `LanguageFilter` audience.
<!-- for: mcp -->
Check these while configuring a leaderboard; add one only when the case fits.

Video models: `{{setting:play_video_percentage}}` (keep clips short, task design rule 5). Text models: `{{setting:translate_text_assets}}` for English text, else target speakers of the text's language with `{{filter:language}}` (Key Gotcha 9). Rendered text in images is never translated: give it its own leaderboard on a language-filtered audience.
<!-- for: all -->

## Responses per matchup (`min_responses_per_matchup`)

<!-- for: sdk -->
Keep `min_responses_per_matchup` at **5 or more** on every leaderboard (task design rule 6 in the main guide). `create_leaderboard` defaults to 5; with 3, one labeler who misreads the question decides a third of a matchup. The SDK only rejects values below 3. Leaderboards created with an older SDK may hold 3: check `leaderboard.min_responses_per_matchup` and raise it with `leaderboard.update(min_responses_per_matchup=5)`. Pick `level_of_detail` so the budget covers it: one leaderboard needs at least models × (models − 1) / 2 × prompts × `min_responses_per_matchup` responses for one round of every pair on every prompt (3 models, 6 prompts, 5 per matchup = 90).
<!-- for: mcp -->
Keep `min_responses_per_matchup` at **5 or more** on every leaderboard (default 5; values below 3 are rejected). With 3, one labeler who misreads the question decides a third of a matchup. Pick `level_of_detail` so the budget covers it: one leaderboard needs at least models × (models − 1) / 2 × prompts × `min_responses_per_matchup` responses for one round of every pair on every prompt (3 models, 6 prompts, 5 per matchup = 90).
<!-- for: all -->

## Prompts shown to labelers

<!-- for: sdk -->
A prompt shown to labelers (`show_prompt=True`, e.g. on a prompt-alignment leaderboard) is a context: one sentence under 150 characters, holding only what the question checks (task design rule 3). When the generation prompts are longer, register a short display text as each benchmark prompt, give it a stable identifier, keep the full generation prompt in your own data, and pair every model's media through `identifiers`:

```python
benchmark = client.mri.create_new_benchmark(
    name="Text-to-image",
    identifiers=["p01", "p02"],                 # stable ids; your full generation prompts stay keyed by these
    prompts=["A cat in a red scarf on a sofa", "A city street at night in the rain"],  # display text, < 150 chars
)
benchmark.evaluate_model(name="model-a", media=["a/p01.png", "a/p02.png"], identifiers=["p01", "p02"])
```
<!-- for: mcp -->
A prompt shown to labelers (`show_prompt: true`, e.g. on a prompt-alignment leaderboard) is a context: one sentence under 150 characters, holding only what the question checks (task design rule 3). When generation prompts are longer, register a short display text as each benchmark prompt, give it a stable identifier, keep the full generation prompt in your own data, and pair every model's media through `identifiers`.
<!-- for: all -->

## Response budgets (`level_of_detail`)

`level_of_detail` accepts a named level or a positive integer response budget. Named levels map to fixed budgets:

| Level | Budget |
|-------|--------|
| `"debug"` | 20 |
| `"low"` | 2,000 |
| `"medium"` | 4,000 |
| `"high"` | 8,000 |
| `"very high"` | 16,000 |

<!-- for: sdk -->
`leaderboard.response_budget` always returns the exact budget. The `level_of_detail` getter returns a named level only on an **exact** budget match and `"custom"` otherwise. Booleans are rejected; a non-positive or non-integer budget raises "Response budget must be a positive integer". Changing the budget applies to future evaluations — already-computed standings are not recomputed.

```python
print(leaderboard.level_of_detail)   # "low"
leaderboard.update(level_of_detail=5000)
print(leaderboard.level_of_detail)   # "custom"
print(leaderboard.response_budget)   # 5000
```

## Updating a leaderboard (`leaderboard.update()`)

`update()` is the single entry point for every mutable leaderboard setting. The properties (`name`, `level_of_detail`, `min_responses_per_matchup`, …) are read-only — assigning to them raises `AttributeError`.

```python
def update(
    self,
    name: str | None = None,
    level_of_detail: LevelOfDetail | int | None = None,
    min_responses_per_matchup: int | None = None,
    vote_aggregation: VoteAggregation | None = None,
) -> None: ...
```

Only the arguments you pass are changed; anything omitted keeps its stored value, and all changes go out in a single PATCH request. A no-argument `update()` sends an empty patch (it does not resend the current state).

| Argument | Validation / effect |
|----------|---------------------|
| `name` | Non-empty string (≥ 1 char), else `ValueError` |
| `level_of_detail` | Named level (`"debug"`/`"low"`/`"medium"`/`"high"`/`"very high"`) or a positive int budget. Takes effect for future evaluations; already-computed standings are not recomputed |
| `min_responses_per_matchup` | `int` and ≥ `3`; `bool` is explicitly rejected, else `ValueError`. Use 5 or more (task design rule 6) |
| `vote_aggregation` | A `VoteAggregation` member, else `ValueError`. Because standings are derived from raw responses on every read, changing this re-counts already-collected responses (no re-evaluation needed) |

```python
leaderboard.update(level_of_detail="high")
leaderboard.update(min_responses_per_matchup=5)
leaderboard.update(name="Realism v2")

# Multiple fields in one request:
leaderboard.update(
    name="Realism v2",
    level_of_detail="high",
    min_responses_per_matchup=5,
    vote_aggregation=VoteAggregation.MAJORITY_VOTE,
)
```

## Examples

### Model Benchmark (MRI)

```python
from rapidata import RapidataClient, Tag, VoteAggregation

client = RapidataClient()

benchmark = client.mri.create_new_benchmark(
    name="Text-to-Image Benchmark",
    identifiers=["mountain", "city", "wizard"],
    prompts=[
        "A serene mountain landscape",
        "A futuristic city at night",
        "A wise wizard portrait",
    ],
    # Each inner entry may mix Tag objects and bare strings; a bare string becomes
    # Tag(value, category=None).
    tags=[
        [Tag("outdoor", category="scene"), "nature"],
        [Tag("outdoor", category="scene"), "urban"],
        [Tag("portrait", category="subject")],
    ],
    # Per-prompt provenance: an Origin or a plain string (mapped to Origin(source)).
    origins=["coco", "coco", "wikiart"],
)

# Replace the tags of / set the origin on an already-registered prompt.
# A field left as None is not sent and stays unchanged.
benchmark.update_prompt("wizard", tags=["portrait", "fantasy"], origin="wikiart")

# tags is the values-only view (categories dropped, kept for backwards
# compatibility); structured_tags and origins keep the full objects. All three are
# aligned by index with benchmark.prompts.
print(benchmark.tags, benchmark.structured_tags, benchmark.origins)

# Every tag in the benchmark with the number of prompts carrying it, in one request
print(benchmark.get_tag_counts())

leaderboard = benchmark.create_leaderboard(
    name="Prompt Adherence (outdoor)",
    instruction="Which image matches the description better?",
    show_prompt=True,
    # Scope which benchmark prompts this leaderboard collects matchups for: a prompt
    # is used if it carries an included tag and no excluded one. excluded_tags always
    # wins, and a non-empty included_tags drops untagged prompts. Matching is on the
    # tag value only — categories are irrelevant. Applied when a run starts, and fixed
    # at creation: to re-scope, create a new leaderboard.
    included_tags=["outdoor"],
    excluded_tags=["urban"],
    # level_of_detail also accepts a positive integer response budget instead of a
    # named level ("debug" 20, "low" 2000, "medium" 4000, "high" 8000,
    # "very high" 16000).
    level_of_detail=5000,
    min_responses_per_matchup=5,  # default 5; never lower it
    # How per-matchup annotator responses are aggregated into a matchup result:
    # MAJORITY_VOTE (default) collapses each matchup to one win (ties split 0.5/0.5)
    # so every matchup weighs the same; ALL_VOTES counts each response as its own
    # matchup, so heavily-answered matchups dominate the standings.
    vote_aggregation=VoteAggregation.ALL_VOTES,
)

print(leaderboard.included_tags, leaderboard.excluded_tags)  # copies; [] when unset
print(leaderboard.response_budget)  # 5000
print(leaderboard.level_of_detail)  # "custom" — a name only on an exact budget match
print(leaderboard.vote_aggregation)  # VoteAggregation.ALL_VOTES

# name, level_of_detail, min_responses_per_matchup, and vote_aggregation are
# read-only — assigning to them raises AttributeError. Change any of them through
# update(); only the arguments you pass change, and all go out in one request.
leaderboard.update(
    name="Prompt Adherence v2",
    level_of_detail="high",        # named level or a positive integer budget
    min_responses_per_matchup=5,   # 5 or more; the SDK rejects < 3
    vote_aggregation=VoteAggregation.MAJORITY_VOTE,
)

# Evaluate models (creates, uploads, and submits in one step)
benchmark.evaluate_model(
    name="DALL-E 3",
    media=["dalle_mountain.png", "dalle_city.png", "dalle_wizard.png"],
    identifiers=["mountain", "city", "wizard"],
)

benchmark.evaluate_model(
    name="Midjourney v6",
    media=["mj_mountain.png", "mj_city.png", "mj_wizard.png"],
    identifiers=["mountain", "city", "wizard"],
)

# Pricing is separate participant metadata: add the model first, then attach the
# vendor's list price (USD per unit) so it is plotted on the benchmark's
# "Score vs. cost" chart. Skip this if you don't know the price.
midjourney = next(p for p in benchmark.participants if p.name == "Midjourney v6")
midjourney.set_price(0.04, unit="image")   # "image" | "video_second" | "million_tokens" | "sample"

# Leaderboard-level results
standings = leaderboard.get_standings()
print(standings)

# Benchmark-level aggregation across leaderboards
overall = benchmark.get_overall_standings()
matrix = benchmark.get_win_loss_matrix()
```

### Model Benchmark — Staged Submission

```python
from rapidata import RapidataClient

client = RapidataClient()

benchmark = client.mri.get_benchmark_by_id("benchmark_id")

# Add models without submitting
benchmark.add_model(
    name="DALL-E 3",
    media=["dalle_mountain.png", "dalle_city.png", "dalle_wizard.png"],
    identifiers=["mountain", "city", "wizard"],
)

benchmark.add_model(
    name="Midjourney v6",
    media=["mj_mountain.png", "mj_city.png", "mj_wizard.png"],
    identifiers=["mountain", "city", "wizard"],
)

# Update participant metadata after adding: rename, or set / clear the list price
# (USD per unit). Pricing is never part of add_model / evaluate_model.
dalle = next(p for p in benchmark.participants if p.name == "DALL-E 3")
dalle.set_price(0.04, unit="image")
print(dalle.price, dalle.price_unit)  # 0.04 image
# dalle.clear_price()                 # -> None None; model leaves the cost chart

# Inspect participants before submitting
for p in benchmark.participants:
    print(p.name, p.status, p.price, p.price_unit)

# Optional advisory gate: require every prompt to be filled with at least N samples.
# Only the arguments you pass change; omitted ones keep their stored value.
# min_assets_per_prompt must be an int >= 2 (bool is rejected).
benchmark.update(min_assets_per_prompt=4)

# Submit all SUBMITTABLE participants in a single batch request. They
# are evaluated symmetrically as one run — each model is compared against every other
# and against the benchmark's already-submitted field, rather than as separate
# per-participant runs.
# Participants without samples (CREATED) are skipped and named in a warning.
#
# The gate is advisory, not a rejection: submission always completes and participants
# are marked SUBMITTED. If any submitted participant filled a prompt below the required
# samples-per-prompt, run() emits a single aggregated logger.warning listing each
# participant and its shortfall prompts, e.g. "DALL-E 3: 'mountain' (2/4)".
benchmark.run()
```
<!-- for: mcp -->
Changing the budget applies to future evaluations — already-computed standings are not recomputed. Changing `vote_aggregation` re-counts already-collected responses immediately (no re-evaluation needed). `included_tags` and `excluded_tags` are fixed at creation — create a new leaderboard to re-scope.
