# Decisions

Decisions on how this repository works, one line each, newest first. Every
line is the maintainer's unless it says otherwise; each "because" is the
agent's derivation of the reason from the question and the evidence, not the
maintainer's words. A reading that narrows a line here quotes the line.

- 2026-12-07 — pinning, current thinking: don't pin to the SHA for our
  workflows, and don't pin for outside ones with a reasonable level of
  trust; an outside action may be pinned in limited circumstances, given
  merit and a reason, and general distrust of a hypothetical, unlikely issue
  is not one, because each pin is toil for the maintainer that buys no real
  security ([comment](https://github.com/mark-brannan/.github/pull/144#discussion_r4838034218);
  this reverses the SHA-pin-everything proposal in
  [#143](https://github.com/mark-brannan/.github/pull/143)).
- 2026-09-09 — pinning: no pinning, anywhere, ever; `prose-budget`,
  `ci-gate`, `secret-scan` and `claude-review` stay on `@main`, because a
  fix or a break here should reach every consumer on its next run
  ([#18](https://github.com/mark-brannan/.github/issues/18#issuecomment-5595815694)).
