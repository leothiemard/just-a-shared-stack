# Upstream fidelity

On 2026-10-27, the user approved restoring the borrowed workflows instead of maintaining behavioral rewrites. Upstream behavior is the default. Names, supported models, harness APIs and portable paths may need small patches; budgets, gates, permissions and output contracts are deliberate behavior and must not change silently.

## Adopted sources

| Source | Adopted commit | Skills |
| --- | --- | --- |
| [Theo's tstack](https://github.com/t3dotgg/tstack) | `b4260d887cf22bd26617cdf86847138577d46414` | council, sol-loop, full-stop, full-send, file-pr, babysit-pr, leaving-pr-comments, catch-up |
| [Matt Pocock's skills](https://github.com/mattpocock/skills) | `59db609eb1e18aaf59b63284d0e52255aff0c63c` | writing-for-agents |

`sources.json` maps each complete upstream folder to its local folder. Original audit identifiers and folder hashes remain historical provenance; reviewed commits advance only for the adopted folders.

### Removed skills

On 2026-12-18, the user removed thirteen skills that no session outside this repository had invoked between 2026-11-13 and 2026-12-18, so they stop loading into every session: Matt's diagnosing-bugs, grilling, handoff and retro; Lauren's blast-radius and create-verification-skill (which also called pstack companions that are off on these boxes); all five Sanity skills; the Lombiq tailwind-4-docs; and the local reward-loop. Their sources, patches and licenses left with them; git history keeps the adapted copies. A project that needs the Sanity or Tailwind guidance installs it from upstream in that project.

### Later adoptions

- 2026-10-28: `council` adopted `1085050f3baed1ac724caa4a8166145fb2ac88af` (resolve known issues and run checks before requesting an audit).
- 2026-11-23: `council` adopted `11e37a74d0a6868c121cd0910ab2b3bd9873b92a` (evaluate delegate findings as they arrive without editing during active reviews, and treat non-blocking delegates as feedback without recording a score); `grilling` adopted `abeeaf95660ba9e8b7c753eb38f441ca707a8823` (dispatch fact-finding sub-agents with a fresh context window); `blast-radius` adopted `7a583913eb1b8d1a0ee76753d1a2cf072e7b54f9` (drop two `why` cross-references in Steps 1 and 4); and Sanity's `sanity-best-practices` and `portable-text-conversion` were refreshed to `828641ff3bae87327ec73844d9c72f38e591842e` with Git update tracking enabled for all five Sanity skills. All other Theo, Matt, and Lauren folders retain the table pins above.
- 2026-12-18: all seven tstack folders adopted `b4260d887cf22bd26617cdf86847138577d46414` (Theo's simplification of the loop, PR and review skills; temporary repro tests are deleted unless they clear the repo's testing bar, with a Verification note in the PR; full-stop marks a PR WIP on pushback; council and sol-loop stop and ask when review fixes grow the PR; file-pr and leaving-pr-comments trust the harness's model name). The user chose to follow upstream in dropping full-send's `sol-loop` step: ask for a sol loop in the prompt when one is wanted. The user also adopted tstack's new `catch-up` skill unchanged. `modernize` and `takeover` remain unadopted.

## Restoration decisions

- Replace the custom council with Theo's three-provider feedback and scored-review workflow. Remove the custom snapshot helper and CLI protocol.
- Restore Theo's review budgets, severity rules, testing-permission grant and PR/CI helper skills. Adopt the captured full-stop trigger, including closing emphasis, as part of the requested upstream workflow. Restore the non-T3 watcher unchanged; T3 continues to use its host watcher.
- Restore Matt's mandatory hard-bug feedback loop, reproduction/minimization gates and helper; exhaustive grilling and final confirmation; temporary-file handoff with suggested skills; broad retrospective; and complete writing/mechanics reference.
- Restore Lauren's general-impact review and project-local verifier generator with feature-map examples and maintenance guidance. Remove the custom Sanity specialization, personal-generator template and hybrid debugging/parity excerpts. No custom variants are retained.
- Keep upstream invocation metadata. `disable-model-invocation` and `argument-hint` are harness fields used by Claude Code; upstream `agents/openai.yaml` files preserve corresponding Codex policy where supplied.

## Complete local patches

On 2026-11-06, the user approved bounded reviews and lean-thread handoffs to
reduce review and cache-rebuild costs. Upstream pins are unchanged.

On 2026-11-24, the user chose to put per-task choices in prompts rather than
patches: `council` returned to upstream (its panel is the latest flagship of
each provider; round caps, a single follow-up reviewer and model pins are
prompted when wanted), and the Gemini Neon reviewer trial left `sol-loop`
(prompt "use Neon" to keep it). The lean-thread handoffs stay. PR
descriptions end with `file-pr`'s model-and-harness line again: the global
rules no longer forbid it, and only the no-AI `Co-Authored-By` rule for
commits remains.

On 2026-11-28, the user ruled that PR screenshots and videos are always uploaded
through the T3 browser and never committed, and chose the fallback: ask the user
to sign in when the browser is signed out of GitHub, otherwise report the local
paths. `full-send` and `babysit-pr` now name the local `pr-media` skill where
they said "when you have a way to upload them"; whether to attach media is
unchanged. Since the 2026-12-18 adoption, full-stop carries the same `pr-media` line as
full-send, and babysit-pr no longer has a screenshot line to patch.

On 2026-12-22, the maintainers chose a "whenever" trigger for `babysit-pr` and
`file-pr`: threads launched by another agent opened and watched PRs without
loading them, because no user had asked. Only the descriptions change.

Theo's three other folders (council, leaving-pr-comments, catch-up) and Matt's writing-for-agents are copied without local modifications. The complete patches are:

- [sol-loop](patches/tstack-sol-loop.patch): hand off the findings so far before reviewer waits above ~150k context.
- [babysit-pr](patches/tstack-babysit-pr.patch): hand off PR state before watching above ~150k context; load whenever a PR is watched, not only when the user asks.
- [file-pr](patches/tstack-file-pr.patch): load whenever a PR is opened, not only when the user asks.
- [full-send](patches/tstack-full-send.patch): attach screenshots with `pr-media`.
- [full-stop](patches/tstack-full-stop.patch): attach screenshots with `pr-media`.

These patches contain every local difference, including added files. Apply them after copying the pinned upstream folders. Keep executable modes and bundled resources. Do not replace upstream invocation fields merely to satisfy a validator for upload-only metadata; validate supported harness fields separately from the common skill format.

## Future updates

Run `python3 scripts/check_upstream.py` (or `--source <name>` for one source) to inspect source changes. It fetches the mapped public scopes into temporary bare repositories, never runs upstream code or edits skills, and writes `report.md` and `report.json` under the ignored `.local/upstream/`. It exits 1 only when a fetch fails; with `--fail-on-change` it also exits 2 when a scope has unreviewed changes, which makes it the proof for the lore's upstream outcome. The Tailwind folder has a folder hash, not a Git commit, so it is not checked. Compare the local folder with its pinned source plus its recorded patch as a separate fidelity check: an upstream-to-upstream result of “unchanged” says nothing about local fidelity. Review resources as well as SKILL.md, retain license notices, update affected patches and record adoption or decline before advancing reviewed commits.
