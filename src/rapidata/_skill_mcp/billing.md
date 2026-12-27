# Billing and cost estimates

## Core Concepts

- **Job Definition**: a reusable configuration for a labeling task (task type, instruction, datapoints, answer options). Types: classification, comparison, ranking, locate, draw, select words, free text.
- **Audience**: annotators selected for **one specific task**. `"global"` is the generic pool with no setup, **curated** pools are pre-trained on a domain (alignment: `aud_MU1GZYoESyO`), **custom** audiences are trained on your own qualification examples.
- **Job**: a running instance of a job definition assigned to an audience.
- **MRI/Benchmark**: compare and rank AI models on leaderboards.

## Cost estimates

Creating a draft job definition returns `estimated_cost_usd` and `budget_left_usd` without spending anything. Present the estimate to the user and get confirmation before calling `start_job`.

This is an **estimate, not the final bill**: it is based on a sample of the job's tasks scaled to the number of responses requested, so the amount actually charged can differ. Early stopping can also lower the final cost by collecting fewer responses than the maximum. For adaptive compare jobs (the compare default) the estimate counts the responses a pair is expected to need, about 21 with the defaults; a classification job with `AdaptiveStopping()` is estimated at its `max_responses` setting per datapoint.

## Billing

Billing is settled per **organization**, so figures cover everything the organization spent — not only the jobs created in this chat. All amounts are in **US dollars**, rounded to the cent.

Use `get_account_balance` to check the organization's billing mode (`prepaid`, `limited`, or `usage`), `budget_left_usd`, `spent_this_period_usd`, `spend_limit_usd`, and `owed_usd`. `owed_usd` covers finalized-but-unpaid invoices plus the settled cost of ended periods not yet invoiced (net of vouchers and discounts), and excludes the current still-accruing period.
