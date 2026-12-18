---
name: changelog-ship
description: Draft, audit, or ship a verified CHANGELOG.md (and optional public /changelog web copy) directly from GitHub origin/main activity and real git diffs in Asia/Shanghai day boundaries, written in Chinese ASD-STE100 short active sentences with clean-worktree safe shipping and remote readback verification. Use when the user asks to "write changelog", "ship changelog", "changelog draft", "更新日志", "发版日志", or "$changelog-ship".
---

# Changelog Ship (`changelog-ship`)

Produce factual, zero-fluff changelogs anchored strictly to what actually landed on `origin/main`—never to commit author timestamps, never to unmerged drafts, and never mutating dirty parallel working trees.

## Modes

1. **`draft` (Read-Only)**:
   - Audit `origin/main` changes for the requested `Asia/Shanghai` date window (default: today `00:00` to now, or user-specified date range).
   - Optionally cross-check active T3 threads in the same project to separate **已合入 `main`** vs. **进行中 / 本地未合入 / 卡点** (citing verbatim T3 `link`s).
   - Post the Markdown draft in chat only. Do NOT modify files, Git refs, or push.
2. **`ship` (Default Publish to `origin/main`)**:
   - Audit `origin/main` for the target complete `Asia/Shanghai` calendar day(s) (default: the most recently completed Beijing day, or today / requested range when the user invokes `ship` manually).
   - Write or update `CHANGELOG.md` on `origin/main` using a clean checkout/worktree, push ONLY `CHANGELOG.md` without force, and verify remote SHA + byte-for-byte content readback.
   - Forbidden in `ship`: `git stash`, `git reset --hard`, `git push --force`, creating branches/PRs/issues/tags/GitHub Releases, or triggering deployments.
3. **`web` (Optional Public `/changelog` Copy Filter)**:
   - When updating user-facing web changelogs (e.g. `site/changelog/` or `changelog.js`), strip all internal developer jargon (`Playwright`, `f(t)`, `TLC`, `OAuth`, `SHA-256`, `JSON`, internal model names, internal SKU/preset codes, latency ms, USD cost) and lead with user-visible visuals/videos plus at most 3 plain-language value bullets per release.

---

## Step 1 — Establish Ground Truth on `origin/main`

1. Resolve target repo path and GitHub `owner/repo` from `git remote get-url origin`.
2. Determine the exact `Asia/Shanghai` (`+08:00`) date window. If running late or covering an explicit range (e.g., bootstrap of a repo's first `CHANGELOG.md`), state the exact covered dates explicitly.
3. Run `git fetch origin main` (read-only against local working tree).
4. Query GitHub Branch Activity API first to obtain **actual branch-landing timestamps** and `before`/`after` SHAs (do NOT rely on `authorDate` or `committerDate` alone):
   ```bash
   gh api "repos/<owner>/<repo>/activity?ref=refs/heads/main&per_page=100" --paginate
   ```
   - Group events by `Asia/Shanghai` calendar day of `timestamp` (when commits actually entered `refs/heads/main`).
   - If the GitHub Activity API is unavailable, truncated, or lacks older days in a backfill range, explicitly record the fallback/evidence gap; never silently substitute author timestamps as landing proof, and never report missing evidence as "no changes".
5. Verify remote `HEAD`, commit reachability from `origin/main`, deduplicate merges and repeated pushes, and **exclude** prior `CHANGELOG.md`-only release commits.
6. Inspect actual `git diff <before>..<after>` (file stats, key modules, docs, skills, scripts) — never summarize solely from commit titles.

---

## Step 2 — Classify & Write Story-Driven UX + DX + AX Entries

1. **Reverse-chronological workday headings (only days with commits)**:
   ```markdown
   # Changelog

   ## YYYY-MM-DD（周X · N 次提交）

   基线范围：[提交对比 `<before>...<after>`](https://github.com/<owner>/<repo>/compare/<before>...<after>)。

   ### UX · 用户体验

   - ...

   ### DX · 开发者体验

   - ...

   ### AX · Agent 体验（Agent as Developer / Agent as User）

   - ...

   ### 提交清单

   - [`<short_sha>`](https://github.com/<owner>/<repo>/commit/<full_sha>) <commit subject>
   ```
   - Organize every workday across **three lenses**:
     - **UX（用户体验）**: What designers, pattern makers, reviewers, or human teammates can now accomplish that used to block or slow them down.
     - **DX（开发者体验）**: How human engineers and maintainers build, debug, verify (`$verify`), deploy, secure, and maintain the repo more cleanly.
     - **AX（Agent 体验）**: Explicitly cover BOTH **Agent as Developer** (coding, verifying, gating, orchestrating sandboxes/benchmarks) and **Agent as User** (consuming WebMCP, `/mcp`, viewers, CAD/3D engines directly like an end user).
   - Omit empty subsections (skip any lens that had zero real changes that day) and omit days with zero non-changelog commits.
   - Include clickable GitHub compare and per-commit SHA links under `### 提交清单` for every deduplicated non-merge commit that landed on `origin/main` that day.
   - If production deployment lags `origin/main`, add `### 已合入 main，待部署` and state the live deployed SHA vs. `origin/main` SHA.
   - Clearly distinguish shipped product features from prototypes or internal tools. Omit in-progress/unmerged work from `CHANGELOG.md`.
2. **Natural Story Writing Rules (No Rigid Boilerplate)**:
   - Tell a clear, concrete story for each item: who was stuck or couldn't do what before, and what they can now do after this change.
   - Do NOT force a mechanical fixed sentence template; write naturally in crisp Simplified Chinese and active voice so any human reader immediately gets the point.
   - Keep code identifiers, CLI commands, filenames, and proper nouns verbatim. Use one consistent name per entity across the whole file.
   - Mark any claim lacking runtime/test evidence as `未验证`.
   - Re-read every entry before saving to confirm it is grounded in real `git diff` and tells a clear before-vs-after story.
3. **Preserve Existing History Byte-for-Byte**:
   - When `CHANGELOG.md` already exists, preserve all earlier `## YYYY-MM-DD` sections verbatim (byte-for-byte).
   - Update or insert ONLY the target date section(s), ensuring no duplicate date headings.
   - If the target date has zero substantive changes beyond prior changelog commits, skip committing (in `draft`, output `今日暂无新增变更`).

---

## Step 3 — Safe Shipping Without Touching Dirty Worktrees (`ship` Mode)

1. Check `git status --porcelain` in the main repository checkout.
2. **If the main checkout has ANY uncommitted, untracked, or parallel work** (or is not on `main`):
   - **Preserve it untouched.** Do NOT run `git stash` or `git reset`.
   - Create an isolated temporary worktree directly at `origin/main`:
     ```bash
     WORKTREE_DIR=$(mktemp -d /tmp/changelog-ship-XXXXXX)
     git -C "<repo>" worktree add --detach "$WORKTREE_DIR" origin/main
     ```
   - Write `CHANGELOG.md` inside `$WORKTREE_DIR`, verify UTF-8 encoding and single trailing LF, and verify `git status --short` shows ONLY `CHANGELOG.md`.
   - Re-fetch `origin main` right before committing/pushing. If `origin/main` advanced in the meantime, recompute safely on the new `origin/main` (or abort and report if unsafe).
   - Commit ONLY `CHANGELOG.md` (`docs(changelog): update CHANGELOG.md for YYYY-MM-DD`) and push directly to `origin/main` without force:
     ```bash
     git -C "$WORKTREE_DIR" push origin HEAD:refs/heads/main
     ```
   - Always remove the temporary worktree afterward:
     ```bash
     git -C "<repo>" worktree remove --force "$WORKTREE_DIR"
     ```
3. **If the main checkout is clean and on `main`**:
   - Fast-forward `git merge --ff-only origin/main`, write `CHANGELOG.md`, commit ONLY `CHANGELOG.md`, re-fetch, and `git push origin main`.
   - After pushing via a temp worktree, do NOT force-reset a dirty main checkout; report both local `HEAD` and remote `origin/main` tips clearly.

---

## Step 4 — Mandatory Pre-Push & Post-Push Readback Verification

1. **Pre-commit readback**:
   - Read back the full target section of `CHANGELOG.md`.
   - Confirm UTF-8 encoding, single trailing LF, zero duplicate `## YYYY-MM-DD` headings, intact historical sections, and every bullet backed by real `git diff` + SHA evidence.
2. **Post-push readback**:
   - Run `git fetch origin main` and compare local pushed SHA against `git rev-parse origin/main`.
   - Fetch the remote `CHANGELOG.md` via `gh api repos/<owner>/<repo>/contents/CHANGELOG.md?ref=main` (or `git show origin/main:CHANGELOG.md`) and compare SHA-256 byte-for-byte with the written file.
   - Verify the pushed commit touched ONLY `CHANGELOG.md` (`git show --stat --oneline <sha>`).
3. **Structured Handoff Report**:
   - Follow Chinese ASD-STE100 format: single result sentence → 已完成事项与验收（含 `保留项 / 排除项 / 用途 / 格式依据` 与分行 `读回 → 比对 → 验收结果`）→ 取舍和分诊 → 待核对项（明确标出任何 `未验证` 的运行时/部署项）.
   - Include clickable remote commit/file links (`https://github.com/<owner>/<repo>/blob/<sha>/CHANGELOG.md` and compare range `https://github.com/<owner>/<repo>/compare/<before>...<after>`).
