# Project Agent Instructions

These instructions apply to every agent working anywhere in this repository.
Claude Code follows `CLAUDE.md`, the implementing worker (Antigravity or Codex) follows the "For the worker" section at the end of this file, and the Antigravity independent reviewer follows `.agents/agents/code-reviewer/agent.md` for role-specific guidance.

## Source of truth and scope

- Treat the current repository source, tests, and Git history as the implementation source of truth.
- Preserve unrelated user or agent changes. Do not reset, stash, delete, or overwrite work you do not own.
- Keep each branch and pull request limited to one coherent task. Do not mix unrelated cleanup, formatting, generated files, recordings, models, outputs, logs, caches, local configuration, or machine-specific paths into a change.
- Treat changes to CLI arguments, exit codes, JSON or TOML schemas, API endpoints, lifecycle phases, filesystem layout, runtime state, configuration keys, and other public interfaces as shared contract changes. Document and test them explicitly.

## Pull Request workflow

Work is tracked as GitHub issues. Claude Code plans each issue, including a Scope that lists the paths the worker may write.
A worker (Antigravity for ordinary issues, Codex for the ones that need it) implements the issue in its own worktree on an `ai/issue-N` branch based on the default branch, and never commits or pushes.
Claude Code then verifies on the host, commits, pushes, and opens a draft Pull Request. The step-by-step procedure is the `ai-run` skill of the `rw-ai-workflow` Claude Code plugin (https://github.com/RichardstGG/rw-ai-workflow), which is not part of this repository.
Its gated auto-merge is on here (`RW_AUTO_MERGE=true`, maintainer decision 2026-12-22): Claude Code merges a Pull Request that matches its issue, only through the plugin's `auto-merge.sh` and only when every gate passes.
Pull Requests that touch architecture or contract documents, agent instructions, or `.github/` (the `RW_HUMAN_REVIEW` list in the project's `config.sh`), or whose issue is labelled `ai:human-review`, are merged by the human maintainer. So is any Pull Request the script does not merge, including when a permission check blocks it.

Use this principle:

> One PR = one coherent, reviewable change (one issue).

Before opening a Pull Request, Claude Code:

1. Reviews the complete diff and confirms it contains only the intended change.
2. Runs `./scripts/ai/verify.sh` on the host and any targeted manual validation.
3. Commits only the files the worker reported changing.
4. Reports the Pull Request URL, commits, behavior changes, verification results, compatibility impact, and known limitations to the user.

The review lifecycle is: draft Pull Request → Antigravity independent review → fixes applied through a fresh worker run if needed → `auto-merge.sh` merges when every gate passes; otherwise the human maintainer gives final approval or requests changes, and merges. The review runs in a separate session from the implementation, also when Antigravity implemented the issue.

The following restrictions are mandatory:

- Never push directly to the default branch.
- Never approve your own Pull Request, and never merge one except through `auto-merge.sh` as described above. Do not run `gh pr merge` directly or work around a gate or a permission check.
- Never bypass branch protection or required checks.
- Never commit secrets, credentials, private local configuration, personal recordings, generated outputs, models, caches, logs, or unrelated machine-specific data.
- Final approval and merge of every Pull Request that `auto-merge.sh` does not merge are performed by the human maintainer.

If subsequent work depends on the Pull Request being merged, stop after reporting the Pull Request and wait for the user. If the next work is genuinely independent, it may continue on a separate branch based on the default branch; do not create unnecessary stacked Pull Request dependencies.

## Windows test station

- For path/encoding, CLI/API, settings, or UI launch changes, request the `basic`
  Windows profile after local checks and pushing a reviewable commit. Pure docs or
  prompt changes normally do not need it. Assess affected behavior, not only filenames.
- Engine/process changes also need relevant real Windows validation; recording/device
  changes need the `microphone` profile and any additional targeted checks. The `gpu`
  profile only covers Vulkan whisper file transcription, not stop/force-stop, LLM,
  installation, or all engine behavior. See `docs/windows-test-station.md` for scope.
- Use the documented dispatch helper with the exact full commit SHA, trusted repository
  branch, profile and reason. This workflow is authorized for project testing only.
  Do not dispatch external/fork code or switch the workflow ref away from `main`.
- Hardware profiles require a test window opened by the PC user. Agents must not open
  or extend it themselves. Basic tests do not require a hardware window.
- Check existing runs before dispatch; avoid duplicate requests. Match request ID and
  SHA when reading results. Offline, cancelled, blocked, missing report, timeout and
  skipped tests must be reported explicitly, never as a pass. Read the result before
  claiming Windows verification. Report mock versus actual hardware evidence separately.
- Upload only the station summary. Keep raw logs, recordings, transcripts, models,
  machine configuration and credentials local. Station failures are reported on the
  issue or Pull Request; they do not permit automatic merge.

## Changelog

- Do not update `CHANGELOG.md` in feature or fix Pull Requests.
- The maintainer periodically hands Antigravity the prompt in `docs/changelog-update.md`.
  Antigravity edits only `CHANGELOG.md` on an `antigravity/changelog-*`
  branch and opens a Pull Request; Claude reviews it with the checklist in that file.
  Outside this and the issues it is given as the worker, Antigravity only reviews; it never approves or merges.
  The same rule is in `.agents/agents/code-reviewer/agent.md`.

## Completion and reporting

- Do not claim a milestone is complete until the diff has been reviewed and applicable verification has passed.
- Clearly distinguish automated tests, mock tests, static validation, manual tests, hardware tests, and untested behavior.
- If a check cannot run, state why, what was still verified, and the exact environment or command needed to finish verification.
- Keep the working tree status and any unrelated pre-existing changes explicit in the final report.

## For the worker
- 只修改 issue 的 Scope 列出的路徑（Scope 只限制寫入，讀取不限）。
- 不要 git commit / push（.git 在 sandbox 中是唯讀的）。
- 不要安裝套件（沒有網路）。缺依賴就回報 blocked。
- 需要暫存目錄時：TMPDIR="$PWD/.tmp" <command>
- 完成後執行 ./scripts/ai/verify.sh --sandbox。被環境擋下的步驟（socket、D-Bus、網路）會印出 ENV_LIMITED，如實回報，不要視為失敗。
- 無法在 sandbox 驗證的項目（實機、CI）一律放進 QUESTIONS。
- 完成後把報告寫到 worktree 的 `.tmp/rw/report.md`，只用以下格式，不要貼完整 diff：
  STATUS: done | blocked | partial
  SUMMARY: <3 行內>
  FILES: <改了哪些檔>
  TESTS: <跑了什麼、結果>
  ENV_LIMITED: <被環境擋下的測試，否則 none>
  COMMIT_MESSAGE: <conventional commit 一行>
  QUESTIONS: <blocked 或需人工驗證時要問的問題，否則 none>
