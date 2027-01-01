# Agent decisions

Append-only. Each entry is a call an agent made in pencil: a default it took
under the one-way-door test, with its undo. Written by `agent-decision`; the
heading is the UTC stamp, so `agent_decisions.md#<stamp>` links one entry.

### 20261007t103436z
- pr-title exempts PRs opened by a Bot account (Dependabot, release-please) Undo: delete the AUTHOR_TYPE=Bot early exit in pr-title.yml ([#50](https://github.com/mark-brannan/.github/pull/50))
- pr-title reads the live title from the API, falling back to the event payload, so callers keep default pull_request types instead of adding edited Undo: use EVENT_TITLE only and document the edited trigger ([#50](https://github.com/mark-brannan/.github/pull/50))
- pr-title PATTERN accepts an optional (scope) and ! after the area Undo: drop (\([^)]+\))?!? from PATTERN ([#50](https://github.com/mark-brannan/.github/pull/50))

### 20261009t063120z
- The complexity job takes pull-requests: write so it can post its summary as a PR comment; callers grant it or get a notice Undo: drop the permission and the comment step; the summary stays in the run ([#60](https://github.com/mark-brannan/.github/pull/60))

### 20261009t063954z
- The complexity job declares no permissions and inherits the caller's grant; a caller without pull-requests: write gets a notice, not a failure Undo: declare contents: read and pull-requests: write on the job again; every caller must then grant both ([#60](https://github.com/mark-brannan/.github/pull/60))

### 20261013t202807z
- duplication leaves Markdown, plain text, JSON, lockfiles, SVG, vendor/ and node_modules/ out of both checks Undo: empty IGNORE and SKIP_* in duplication.py ([#66](https://github.com/mark-brannan/.github/pull/66))

### 20261013t202825z
- a duplication clone is keyed by its two copies' paths and space-squeezed text, no line numbers Undo: switch to jscpd --baseline-from-ref ([#66](https://github.com/mark-brannan/.github/pull/66))

### 20261013t202840z
- a repeated literal is a quoted string (double, single or backtick, optional r/b/u/f prefix) whose opening quote is not glued to a word Undo: edit LITERAL in duplication.py ([#66](https://github.com/mark-brannan/.github/pull/66))

### 20261013t202850z
- jscpd is installed with --ignore-scripts Undo: drop --ignore-scripts in duplication.yml ([#66](https://github.com/mark-brannan/.github/pull/66))

### 20261013t220627z
- claude-review labels are review:skip and review:deep only, no review:run Undo: add a review:run arm to the triage case ([#69](https://github.com/mark-brannan/.github/pull/69))

### 20261013t220650z
- claude-review triage thresholds 10/50/800 lines, budget pause at 90 percent, deep model claude-opus-5-5 at --effort high Undo: change the workflow input defaults ([#69](https://github.com/mark-brannan/.github/pull/69))

### 20261013t220706z
- claude-review budget probe fails open: an unanswered probe lets the review run Undo: exit 1 on an empty probe ([#69](https://github.com/mark-brannan/.github/pull/69))

### 20261013t220746z
- claude-review triage puts a diff touching only the mixed-loops design set (CLAUDE.md, .claude/rules, ADRs, decisions) in the skip tier Undo: remove the design arm from the triage decision ([#69](https://github.com/mark-brannan/.github/pull/69))

### 20261013t232107z
- a failed comment count leaves the cap unenforced for that run but blocks auto-escalation Undo: treat a failed count as 0 (or as at-cap) ([#69](https://github.com/mark-brannan/.github/pull/69))

### 20261013t232127z
- the 4-per-PR review cap counts every claude[bot] comment on the PR, review runs and @claude replies alike Undo: count only the 'Claude finished' review comments ([#69](https://github.com/mark-brannan/.github/pull/69))

### 20261013t234215z
- review-metrics reports total_cost_usd under the OAuth token as the API-equivalent price, not a bill Undo: report it as a bill, or drop the dollar figures ([#71](https://github.com/mark-brannan/.github/pull/71))

### 20261013t234233z
- review-metrics counts a resolved, outdated thread as fixed; a rebase that moves the lines also marks it Undo: drop isOutdated from the fixed test ([#71](https://github.com/mark-brannan/.github/pull/71))

### 20261013t234251z
- review-metrics reads a reply as saying fixed by a word list: fixed, done, addressed, applied, resolved in, a sha Undo: edit the FIXED word list ([#71](https://github.com/mark-brannan/.github/pull/71))

### 20261013t234335z
- review-metrics reads a reply as disagreeing, or marking a reversal, by a word list: no, not, won't, disagree, by design, intended, keep/kept, reversal/reversed, out of scope, stays Undo: edit the DECLINED word list ([#71](https://github.com/mark-brannan/.github/pull/71))

### 20261014t011629z
- review_metrics --pace leaves a floor of 2,000 calls in the hourly API budget for other sessions, fixed in code rather than a flag Undo: make FLOOR a flag or change the constant ([#74](https://github.com/mark-brannan/.github/pull/74))

### 20261014t011642z
- review_metrics --pace reads the remaining budget every 100 calls, about 1% extra calls Undo: change Pace.CHECK ([#74](https://github.com/mark-brannan/.github/pull/74))

### 20261014t011657z
- review_metrics --pace sleeps a full hour on a secondary rate limit, since GitHub gives no reset time for it Undo: shorten the sleep in Pace.rest ([#74](https://github.com/mark-brannan/.github/pull/74))

### 20261014t011711z
- review_metrics --pace paces GraphQL thread reads too, though they draw on a separate budget; there are few of them Undo: skip PACE.wait for graphql calls in gh() ([#74](https://github.com/mark-brannan/.github/pull/74))

### 20261017t022328z
- Grade thresholds default to SSIM 0.80 for large and 0.95 for medium, read off one spike (claude_prompts_scratch drafts/2026-10-17-goldens-score-spike.md); they are workflow inputs. Undo: change the large-ssim / medium-ssim defaults in golden-diff.yml and golden-diff.mjs ([#77](https://github.com/mark-brannan/.github/pull/77))

### 20261017t022330z
- Any size change grades large, and the pair is still scored on its top-aligned overlap (common width x min height, no resampling). Undo: drop the sizeChanged clause in grade() and the cropTop scoring in scorePair() ([#77](https://github.com/mark-brannan/.github/pull/77))

### 20261017t022333z
- The report is posted as one sticky PR comment on every grade, noise included, and an earlier comment is updated to say none when a later push changes no golden. Undo: skip the POST when the headline grade is noise in the Post step of golden-diff.yml ([#77](https://github.com/mark-brannan/.github/pull/77))

### 20261017t022335z
- The engine is fetched at github.job_workflow_sha, the commit the called workflow file came from, with no ref input. Undo: add a ref input to golden-diff.yml and pass it to the engine checkout ([#77](https://github.com/mark-brannan/.github/pull/77))

### 20261017t022338z
- No Dependabot npm entry for .github/scripts/golden-diff/, so pngjs, pixelmatch and ssim.js stay at the versions the spike measured. Undo: add an npm entry for /.github/scripts/golden-diff to dependabot.yml ([#77](https://github.com/mark-brannan/.github/pull/77))

### 20261017t071430z
- show-dont-tell: a preview URL satisfies the check only when the repo's opt-in file names its prefix under urls:; without urls: only an image counts, because the agent attribution link https://claude.com/claude-code met the any-https-link default in every agent-written body Undo: restore the any-https-link-off-github.com default in scanBody and its tests (revert 047ba9c) ([#78](https://github.com/mark-brannan/.github/pull/78))

### 20261028t034334z
- README coverage row keeps the clause that the tests job uploads a Cobertura coverage artifact, against the review's suggested cut, because the caller has to set it up Undo: drop the clause from README.md's coverage.yml row ([#102](https://github.com/mark-brannan/.github/pull/102))

### 20261030t084931z
- fixer skips threads with any reply fixer replies post with github.token, not the App fixer reply signature: claude-fixer · model · low · run id update-branch only after a fix commit fixer cost row merged into the run's headless-run artifact via overwrite create-github-app-token@v3 with app-id (deprecated) to match secret name fixer refuses only the risky class, not governing documents ([#106](https://github.com/mark-brannan/.github/pull/106))

### 20261104t221102z
- Keep three renderers of the Try it line (check, portolani generator, Stop hook) rather than one fetched generator: the Stop hook stays offline Undo: add --line mode and have the siblings run it ([#114](https://github.com/mark-brannan/.github/pull/114#discussion_r4472416121)) ([#114](https://github.com/mark-brannan/.github/pull/114))

### 20261106t210701z
- the family switch's direction follows the tier: deep never below Opus (Opus-authored to Fable), default sideways or down (Sonnet-authored to Haiku) Undo: one line in the family switch ([#416](https://github.com/mark-brannan/claude/pull/416))

### 20261108t034828z
- The review workflow's default tier ladder stops at Opus (Sonnet coded it, Opus reviews; never Fable), derived from the 2026-11-06 line that config changes do not need Fable; a Sonnet+Opus co-authored default-tier PR goes to the least present of the two. Undo: add fable to the sonnet) and haiku) orders in the tier-pick step ([#121](https://github.com/mark-brannan/.github/pull/121))

### 20261111t175417z
- Conflict sweep: wakes on Has Conflict instead of dequeued; push to main kept as retry; Mergify rule labels drafts too; delay measured from the later base or branch update before the label Undo: restore the dequeued trigger, drop push-to-main, add -draft to the Mergify rule ([#124](https://github.com/mark-brannan/.github/pull/124))

### 20261112t030830z
- Body-fix fences are named body-old and body-new A CRLF PR body is saved with LF line ends after a fixer edit The fixer saves the PR body in the plan step, before the agent runs A fixer-authored head takes no body pairs either Undo: rename in BODY_FENCE and the critical-review skill; revert the PR ([#126](https://github.com/mark-brannan/.github/pull/126))

### 20261112t035947z
- Removed the Mergify Has Conflict toggle rule outright; existing labels stay inert Undo: restore the .mergify.yml rule ([#128](https://github.com/mark-brannan/.github/pull/128))

### 20261112t035951z
- Older two-part latency notices are read as their sum Undo: drop the sum fallback in parse_notice ([#128](https://github.com/mark-brannan/.github/pull/128))

### 20261201t081205z
- denial listing names the tool and nothing of its input, parity with the review step Undo: print a command's first word in the listing ([#135](https://github.com/mark-brannan/.github/pull/135))

### 20261201t082121z
- prose-budget base is origin/<base branch>, not HEAD^1, so it also holds when a caller checks out the PR head Undo: swap the one BASE= line for HEAD^1 ([#136](https://github.com/mark-brannan/.github/pull/136))

### 20261201t082126z
- no committed test for the prose-budget base step: one would need a new CI job, which this batch adds none of; a throwaway reproduction stands in Undo: add a .test.py and its CI job once Solace agrees the job ([#136](https://github.com/mark-brannan/.github/pull/136))

### 20261201t082831z
- Left permission-issues out of the release App token: the App is not granted issues, and asking for it fails the token Undo: add permission-issues: write once the App holds issues ([#137](https://github.com/mark-brannan/.github/pull/137))

### 20261201t082839z
- Publish run id taken from the dispatch API's return_run_details, not gh workflow run's printed URL Undo: revert the publish step ([#137](https://github.com/mark-brannan/.github/pull/137))

### 20261201t110911z
- The arete re-read also covers the follow-up skip, not only the cap Undo: drop |follow-up:* from triage's case ([#138](https://github.com/mark-brannan/.github/pull/138))

### 20261201t110916z
- The re-read past the cap runs arete-check alone, not maxims-check Undo: set maxims=true on the re-read ([#138](https://github.com/mark-brannan/.github/pull/138))

### 20261201t110920z
- A failed lookup of the arete hold comment runs no re-read and leaves the hold as it was Undo: treat a failed lookup as held ([#138](https://github.com/mark-brannan/.github/pull/138))

### 20261201t111934z
- A failed reviews lookup in triage's arete re-read re-reads rather than skipping Undo: skip the re-read on a failed reviews lookup ([#138](https://github.com/mark-brannan/.github/pull/138))

### 20261201t121743z
- fixer: the script-provable no-op cases (suggestion already in the file, body pair with equal texts) are rejected and resolved, not left fixer: a rejection on a file the agent edited is left open and the edit undone fixer: agent answer shape rejected:true+why; done and rejected together read as done Undo: revert ([#139](https://github.com/mark-brannan/.github/pull/139))

### 20261201t122555z
- fixer: an agent rejection on a file a suggestion changed in this run is left open; script no-op cases stay left (first head's pencil withdrawn on review) Undo: revert ([#139](https://github.com/mark-brannan/.github/pull/139#discussion_r4754015836)) ([#139](https://github.com/mark-brannan/.github/pull/139))

### 20261203t233729z
- fixer on a comment: only claude[bot]'s comments start it; it runs whole (conflicts and easy); a new easy thread waits for this head's review run to finish; callers follow in their own PRs after this merges Undo: revert in the PR ([#142](https://github.com/mark-brannan/.github/pull/142))

### 20261204t000946z
- any top-level claude[bot] comment counts as the review summary for the comment-event fixer; a repo with an @claude workflow pays one fixer job per reply Undo: gate issue_comment on a summary marker written by the review job ([#142](https://github.com/mark-brannan/.github/pull/142))

### 20261204t112025z
- GitHub's own actions/* and github/* exempt from SHA pinning ([#143](https://github.com/mark-brannan/.github/pull/143))

### 20261204t112028z
- outside-actions-pinned reads the whole tree, not only added lines ([#143](https://github.com/mark-brannan/.github/pull/143))

### 20261204t112032z
- release-please-action pinned to v5.0.0 (45996ed) ([#143](https://github.com/mark-brannan/.github/pull/143))

### 20261210t015213z
- pr-labels: PR- and review-triggered runs get no shared concurrency group (overlap allowed) rather than one group per PR, since any shared group lets GitHub cancel a waiting run and leave a red check on the head Undo: revert the concurrency line in pr-labels.yml ([#149](https://github.com/mark-brannan/.github/pull/149))

### 20261210t201259z
- fixer rewrites the body's Head: line after its own push, as prt workers do; review brief unchanged Undo: revert 286a2fc ([#150](https://github.com/mark-brannan/.github/pull/150))

### 20261210t201307z
- fixer and pr-labels App tokens ask only for the permissions their steps use Undo: revert 9a8c8c6 ([#150](https://github.com/mark-brannan/.github/pull/150))

### 20261211t132722z
- CI review prompt names the heredoc --body-file shape for the summary instead of widening the gh pr comment allow pattern Undo: revert the prompt paragraph ([#151](https://github.com/mark-brannan/.github/pull/151))

### 20261212t044331z
- CI review reads the private-terms lists with the agent App token, contents read, scoped to the state repo Undo: swap the token source in the fetch step ([#152](https://github.com/mark-brannan/.github/pull/152))

### 20261212t044338z
- the runner's seeded settings.json gets the two list options set back by jq, since the seed drops them with no state repo Undo: drop the jq line from the provision step ([#152](https://github.com/mark-brannan/.github/pull/152))

### 20261212t044345z
- only the review job provisions the lists; triage and checks agents post nothing through the guard Undo: copy the three steps into the triage and checks jobs ([#152](https://github.com/mark-brannan/.github/pull/152))

### 20261212t044351z
- a seeded review with no agent App secrets fails red before the agent starts Undo: make the secrets check step warn and skip the provision steps ([#152](https://github.com/mark-brannan/.github/pull/152))

### 20261212t044613z
- the caller workflow's comment edit is dropped so claude-code-action runs this PR's review Undo: re-add the caller comment line in its own PR ([#152](https://github.com/mark-brannan/.github/pull/152))

### 20261212t045504z
- the CI private-terms lists go under RUNNER_TEMP/private-terms, not the card's default path the seeded tooling reads as the state checkout Undo: set dir back to HOME/claude_prompts_scratch ([#152](https://github.com/mark-brannan/.github/pull/152#discussion_r4896923929)) ([#152](https://github.com/mark-brannan/.github/pull/152))

### 20261212t045510z
- the review job's secrets check and read-only mint stay a declared copy of the checks job's pair Undo: fold the secrets check and mint into one shared step ([#152](https://github.com/mark-brannan/.github/pull/152))

### 20261216t202233z
- callers subscribe the fixer to pull_request_review_comment and pull_request_review, not issue_comment (zizmor dangerous-triggers high; top-level comments carry no thread) Undo: add issue_comment to a caller; the gate already handles it ([#155](https://github.com/mark-brannan/.github/pull/155))

### 20261216t202236z
- every [blocker] and all prose findings route to the Opus lane; a bot's non-[easy] finding on a governing document gets a hand-off reply, no fix Undo: one line in fixer.py lane() ([#155](https://github.com/mark-brannan/.github/pull/155))

### 20261216t202239z
- Sonnet/Opus fixer lanes capped at 3 rounds per PR (1 on a governing PR); trusted bots claude, mark-brannan-agent, github-advanced-security, coderabbitai, copilot-pull-request-reviewer Undo: fixer-max-rounds input; TRUSTED_BOTS in fixer.py ([#155](https://github.com/mark-brannan/.github/pull/155))

### 20261216t205908z
- an ask is a person's top-level comment posted since the last non-fixer push; signed, / and @ comments are not asks; a governing or prose-only PR sends it to Opus Undo: pr_asks() in fixer.py ([#155](https://github.com/mark-brannan/.github/pull/155))

### 20261216t215440z
- accept the comment-gate in-flight window (push-to-gate minute, issue_comment runs) as a risk rather than widen 18 caller PRs' permissions Undo: hold comment-gate on the runs API, adding actions: read to every caller ([#155](https://github.com/mark-brannan/.github/pull/155))

### 20261216t221521z
- A review skipped because the PR changes its caller workflow passes with a NOT REVIEWED warning instead of failing. Undo: revert the commit on claude-review.yml ([#159](https://github.com/mark-brannan/.github/pull/159))

### 20261218t010302z
- fallback reviewer is the agent App (mark-brannan-agent[bot]), not github-actions[bot], so the summary counter can tell a review from the checks jobs' comments Undo: swap the token for github.token and add a body marker to the summary counter ([#162](https://github.com/mark-brannan/.github/pull/162))

### 20261218t010309z
- the agent-token mint is continue-on-error, falling back to the existing NOT REVIEWED pass Undo: drop continue-on-error on the mint step ([#162](https://github.com/mark-brannan/.github/pull/162))

### 20261220t030208z
- A refused suggestion goes to the author; it is not handed to an agent to repair The parse check is a step in easy-fixes-tests, not a job of its own Undo: revert the PR ([#165](https://github.com/mark-brannan/.github/pull/165))

### 20261220t045730z
- A conflicted golden takes the base's picture, not the branch's The conflict model is Sonnet at medium, not Haiku at low One sweep hands over at most 5 pull requests, up from 2 A conflict the fixer could not resolve is not retried on the same commit The Has Conflict labeller stays in .github for now; the sweep no longer reads it Undo: revert the PR ([#169](https://github.com/mark-brannan/.github/pull/169))

### 20261221t212152z
- A fix lost to a moving branch gets its own reply opening, 'Not landed yet', with a hidden mark, rather than a marked 'Left for the author'. Undo: change the one string in fixer.py's report ([#174](https://github.com/mark-brannan/.github/pull/174))

### 20261221t212156z
- A fixer commit lost only to a moving branch warns rather than turning the check red, and the fixer job's limit is 20 minutes, past its agent steps' limits together. Undo: exit 1 at the end of the commit step, and timeout-minutes back to 15 ([#174](https://github.com/mark-brannan/.github/pull/174))

### 20261221t213312z
- A suggestion whose text rewrites other lines than its thread's goes to its lane's agent instead of being applied by script or left Undo: the misplaced branch in fixer.py plan ([#175](https://github.com/mark-brannan/.github/pull/175))

### 20261222t231045z
- The fixer's own commit is reviewed as new content and spends a max-reviews slot; the cap stays at 4, no fixer skip added Undo: add a triage skip for a head carrying Claude-Fixer-Run and no Claude-Fixer-Carried-Onto ([#177](https://github.com/mark-brannan/.github/pull/177#discussion_r5024756456)) ([#177](https://github.com/mark-brannan/.github/pull/177))

### 20261226t184932z
- complexity downloads use curl --retry 5 alone, not --retry-all-errors Undo: revert the commit ([#185](https://github.com/mark-brannan/.github/pull/185))

### 20261227t085827z
- merge label on .github#186 (item 14, parent 1798309630c97bf00346d0) re-added as the agent App: diff inside brief, CI green on 9f7e137, no open threads; queue refusal was the label's identity only Undo: remove the merge label from mark-brannan/.github#186 ([#186](https://github.com/mark-brannan/.github/pull/186))

### 20261227t110405z
- refuto: a trailing comment beside code is ignored too, not only whole-line comments and docstrings Undo: strip only comments that start a line in refuto.py ([#186](https://github.com/mark-brannan/.github/pull/186#discussion_r5065885193))

### 20261227t223719z
- shared publish.yml takes no inputs; one caller needs none tested on xylarium's next release; no release cut just to test ([#192](https://github.com/mark-brannan/.github/pull/192))

### 20261228t224319z
- A [nit] posted from a person's account counts as a review's when it opens with the agents' signature, and [nit] beside [should], [blocker], [decide] or [judgment] is not a nit A nit whose commit lost a race is deferred at once, not left to the next run When the fixer job broke before its plan, a nit on another commit is not answered Undo: revert #193 ([#193](https://github.com/mark-brannan/.github/pull/193))

### 20261229t020206z
- the security pass runs on Sonnet at medium effort a security finding opens a thread, not only a comment only the count of security findings is public; the report is private hooks/ at a repository root is a built-in security path Undo: delete the thread step, change --model, or edit SECURITY_PATHS in claude-review.yml ([#194](https://github.com/mark-brannan/.github/pull/194))

### 20261230t071124z
- ci-gate's why job always passes and carries the verdict in its name alone, rather than the queue ignoring that name Undo: put exit 1 back in why and exclude ci-gate / not green in .mergify.yml ([#195](https://github.com/mark-brannan/.github/pull/195))

### 20261230t080349z
- the dead Has Conflict trigger in other repos' conflict-sweep callers is left alone Undo: remove the trigger in each caller ([#198](https://github.com/mark-brannan/.github/pull/198))

### 20270101t010743z
- fixer: a person's reply in a thread skips both round caps fixer: a replied thread runs on Sonnet or Opus by path, never Haiku fixer: a person's reply may change what a governing document requires, as far as its words say fixer: an answer resolves a thread only when the reply says resolve or close fixer: a person's reply on a thread an untrusted user opened is taken, without showing the untrusted text ([#202](https://github.com/mark-brannan/.github/pull/202))
