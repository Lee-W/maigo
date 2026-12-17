---
description: MyGO!!!!! 跑一遍——樂奈先看、燈寫計畫、愛音動手、爽世擋、立希驗。
---

<!-- mkdocs-include-start -->

# /maigo:go

開始命令時先讀 [`skills/model-dispatch`](https://github.com/Lee-W/maigo/blob/main/skills/model-dispatch/SKILL.md)
並消費 `--model-profile <path>`；執行角色前依宿主能力解析派工，無 subagents 時依序執行。

> 「It's MyGO!!!!!」

把這件事交給 MyGO!!!!!。從前奏到尾聲，五個人各自負責自己那一段。

## 使用

```
/maigo:go <任務描述>
/maigo:go --worktree <任務描述>   # 在獨立的 worktree（`<repo>/.worktrees/<topic>`）裡跑整趟流程
```

## 流程

完整流程依 [`skills/teammate-flow`](https://github.com/Lee-W/maigo/blob/main/skills/teammate-flow/SKILL.md)——
🐱 樂奈探索 → 🩵 燈寫 plan → 使用者確認 → 🎀 愛音實作 → 🟡 爽世 review → 🟣 立希驗證。

審查與驗證為**順序**進行（先 🟡 爽世擋，通過後才跑 🟣 立希）。

🟣 立希在驗證階段依本機 plugin 的 [顯式驗證契約](https://github.com/Lee-W/maigo/blob/main/docs/reference/hooks.md#explicit-task-verification) 執行 `verify_task.py`。
只有 `passed` 且其他必要檢查全綠才算 PASS。沒有 subagent 時由 orchestrator 執行。

收尾時若當前 branch 尚無 PR，會在 final summary 附上可整段複製的 PR title 與 description 草稿
（不開 PR、不 push），見 teammate-flow 的「Commit message draft + 落地」段。

收尾還會由 orchestrator 寫一份 `summary.md`（為什麼做、做了什麼、怎麼做，含純文字圖）到 plan 所在的
`.maigo/` 目錄，並在 final summary 附上路徑，見 teammate-flow 的「Run summary」段。

收尾時若本次 diff 改變了使用者看得見的輸出（網頁／docs 頁面或 CLI／終端輸出），orchestrator 會在 commit 之後、PR 草稿之前
準備截圖、前後對照的終端輸出，或擷取不到時的待截清單（純重構、只動測試、只改 skill 或 docs 的文字內容等沒有可見差異就整步略過），
見 teammate-flow 的「Commit message draft + 落地」段。

每個 Maigo 回合都要有一句使用者可見的最終回覆，見 [narration 收尾保底](https://github.com/Lee-W/maigo/blob/main/skills/narration/SKILL.md#收尾保底)。

## `--worktree`（opt-in，預設不開）

帶這個旗標時，在 🐱 樂奈開始之前，orchestrator 親自跑：

```bash
git fetch <remote>
root="$(git worktree list --porcelain | head -1 | sed 's/^worktree //')"
git -C "$root" check-ignore -q .worktrees/probe || echo "not ignored — see pre-flight check below"
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/worktree_path.py" --topic "<任務描述>" --cwd "$root"
git worktree add -b <branch> <path> <remote>/<default-branch>
```

`<remote>` 判定：先試 `upstream`，否則退回 `origin`。之後每個 delegate 的 prompt
都要帶上這個 `path` 當 cwd（見
[`skills/teammate-flow`](https://github.com/Lee-W/maigo/blob/main/skills/teammate-flow/SKILL.md)
的 cwd 交辦紀律）。

收尾（🟣 立希全綠、commit 已落地）時印出這個 worktree 的路徑與 branch，明講
「留在原地，等 PR merge 後可用 `/maigo:repo-audit` 看到清理建議」——**不在這裡
自動移除**。細節、`.maigo/` 歸屬規則見
[`skills/git-workflow/references/worktree-automation.md`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/references/worktree-automation.md)。

## 失敗處理

詳見 [`skills/failure-handling`](https://github.com/Lee-W/maigo/blob/main/skills/failure-handling/SKILL.md)。
