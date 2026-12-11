# Strict Review — Output format 骨架

Loaded on demand by [`skills/strict-review/SKILL.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/SKILL.md) — 寫最終審查輸出（Verdict／前置驗證／Checklist／Must-fix／Should-fix／Nit／Evidence pending／Dropped candidates）之前讀。
本檔內文原樣自 SKILL.md 搬出。

```markdown
## Verdict
APPROVED | NEEDS_CHANGES | BLOCKED

## 前置驗證
- `gh pr diff` — 範圍 +A/-B，N 檔（自己核，非轉述）
- 讀 `path:line` 原始碼 — 確認 <rubric 某判斷> 屬實 / 推翻
- timeline 查 linked issue — <有 / 無>

## Checklist
- [x] acceptance match
- [ ] evidence per function — 缺：function_X 沒 output
- [x] edge case coverage
- [ ] convention conformance — 缺：import 排序跟 auth.py:1-10 不一致
- [x] no unsafe pattern
- [x] no unexplained magic
- [x] no TODO evasion
- [x] no defensive bloat
- [x] no completeness theatre

## Must-fix
- `file.py:42` — <problem>
  → **改法：** <concrete change>
  → **為什麼：** <reason / risk>

## Should-fix (non-blocking)
- `other.py:20` — <problem worth fixing, but not worth blocking the merge>
  → **改法：** <concrete change>
  → **為什麼：** <reason / risk>
  （沒有就寫 `(none)`）

## Nit (suggest, don't block)
- `other.py:10` — <small thing> + <suggestion>

## Evidence pending
- `function_X` 執行 output
- edge case `empty input` 的 test 結果

## Dropped candidates
- `file.py:88` — suspected the empty string bypasses the check — does not hold: `parse()` rejects it at `file.py:80` (read the code)

## What's good
- <短列，不灌水>

## Facts corrected from rubric（推翻燈的判斷時才寫，否則省略）
- <rubric 的哪條 Decision / acceptance> — 實查 `path:line` 後推翻，因為 <證據>
```

`/maigo:review` 的持久報告另依
[`review-templates`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/review-templates.md)
產生共用檔頭、最後 review 時間與 reviewed commit；只保留同 source 最新完整報告。
本地「已看完」與 GitHub 已送出分開記錄，不改變審查 verdict。送出形式（approve／comment／request-changes）是裁決 gate 的結果，另記在 metadata 的 `send_form` 與檔頭的 `**送出形式：**`，不改變 verdict。

## Verdict 判定與詞彙對照

這一節是 verdict 規則與詞彙對照的唯一來源；其他文件只連到這裡，不重述。

**(a) 機械規則。** 只有 must-fix 能讓 verdict 變成阻擋：

| 條件 | verdict |
|------|---------|
| 至少一條 must-fix | `NEEDS_CHANGES` 或 `BLOCKED` |
| 0 條 must-fix、至少一條 should-fix 或 nit | `APPROVE_WITH_NITS` |
| 三者都是 0 | `APPROVE` |

Evidence pending 不單獨撐起阻擋。需要擋就寫成一條 must-fix，改法是「附上 X 的實跑證據」。

**(b) Checklist 的 `[ ]`。** 每一個 `[ ]` 必須對應到一條 must-fix；對不上的就是 should-fix，列進 `## Should-fix`，不能單獨撐起 `NEEDS_CHANGES`。增量重審沿用舊 verdict 時同樣適用：未清的 must-fix 維持阻擋，未清的 should-fix 不阻擋。

**(c) 三套詞彙對照。**

| 出現的地方 | 詞彙 |
|-----------|------|
| 🟡 爽世的輸出 | `APPROVED` \| `NEEDS_CHANGES` \| `BLOCKED` |
| 持久報告（metadata、`review.md` 正文、board） | `APPROVE` \| `APPROVE_WITH_NITS` \| `NEEDS_CHANGES` \| `BLOCKED` |
| GitHub `gh pr review` 的送出形式 | approve / comment / request changes（不是 verdict） |

`APPROVED` 依有無 should-fix／nit 對應到 `APPROVE_WITH_NITS` 或 `APPROVE`。`REQUEST_CHANGES` 不是 verdict，只指 GitHub 的送出形式。

**(d) 計數。** `review_report.py publish` 的 `--must-fix`、`--should-fix`、`--nit` 照最終報告的條目數填（三個要一起給；不給就不檢查 verdict，舊呼叫照常）。發佈時機器依 (a) 檢查 verdict，不符就拒絕寫入。`commands/review.md` 裁決 gate 的「降成建議」不改這三個數：gate 不改 verdict。
