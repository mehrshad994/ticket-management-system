# Priority Policy (signed 2026-12-14)

This is the authoritative boundary between ticket
priorities. It was decided by the support team and is
the source of truth for both the triage prompt
(`ai/triage.py`) and the evaluation labels
(`evals/*.jsonl`).

## Urgent

Impact is **systemic or security-critical**:

- an outage affecting **all or most users**
- a security breach, fraud, or data exposed publicly
- **money taken with no delivery at all** - payment
  settled and the customer received nothing

## High

Impact is **limited to one customer or their team**:

- a major feature broken for them
- data loss on their account
- people locked out - including a **whole team** locked
  out by a mistaken suspension, or a lost authenticator
  with no backup codes - even when manual identity
  verification could get them back in

> One customer's team being blocked is never Urgent.
> Urgent requires the problem to be shared by everyone.

## Medium

Bugs that break functionality (crashes, errors, blank
screens, failed operations, severe slowness) even when a
workaround exists; normal questions with a workaround.

## Low

Cosmetic issues, feature requests, simple how-to
questions, and quality annoyances that never break
anything.

## Effects on the evaluation sets

- `evals/triage_dataset.jsonl` ticket 8 ("Paid plan
  features locked") was relabelled High → **Urgent**
  because payment settled with no delivery is Urgent
  under this policy.
- `evals/triage_test.jsonl` ticket 208 (whole team
  suspended by mistake) stays **High** - no money or
  systemic impact involved.
- Changes to labels must always cite a rule from this
  document; labels are never changed just to match the
  model.
