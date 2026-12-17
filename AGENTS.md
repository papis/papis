# AGENTS Instruction

This file contains additional guidance for AI agents and other AI editors.

## AI/Agent Disclosure in Pull Request Descriptions

When creating or publishing a pull request through a CLI tool (e.g.
`gh pr create`) or forge API, include this disclosure in the PR description:

**If human review has *not yet* occurred (use this initially):**
> This pull request includes parts written with AI tools. The code has **not
> yet been reviewed** by a human.

If permitted, also add the `assisted-by-ai` label to the pull request (e.g.
with `gh pr create --label assisted-by-ai` or `gh pr edit --add-label
assisted-by-ai`).

This applies to the PR description text itself, not to commit messages,
branch pushes, or conversational replies.

## Generated Summaries

When generating a summary of your work, consider these points:

- Describe the "why" of the changes, why the proposed solution is the right one.
- Highlight areas of the proposed changes that require careful review.
- Reduce the verbosity of your comments, more text and detail is not always
  better. Avoid flattery, avoid stating the obvious, avoid filler phrases,
  prefer technical clarity over marketing tone.
