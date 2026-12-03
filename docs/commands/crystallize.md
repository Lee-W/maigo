```mermaid
flowchart TD
    Start([使用者: /maigo:crystallize]) --> Load[全讀記憶層<br/>cross + per-project]
    Load --> Empty{記憶層空?}
    Empty -- 是 --> EndEmpty([結束:<br/>沒有可畢業條目])
    Empty -- 否 --> Pick[挑畢業候選<br/>convention 形狀 + 有 consumer<br/>+ 帶強制候選標記的條目]
    Pick --> Pend{帶強制候選標記?<br/>落地狀態待實作?}
    Pend -- 待實作 --> Remind[只收進 summary 提醒<br/>不 propose] --> Summary
    Pend -- 否 / 待篩選 / 已落地 --> Pool[(候選池)]
    Pool --> Next{還有候選?}
    Next -- 是 --> Gate{世界觀隔離}
    Gate -- mujica 世界觀 --> Skip[標記跳過] --> Next
    Gate -- maigo --> Landed{已落地的<br/>強制候選?}
    Landed -- 是 --> AskL[git grep 確認 upstream 後<br/>AskUserQuestion: 退役 / 降級指針<br/>/ 跳過 / 結束]
    AskL -- 退役 / 降級指針 --> Manifest
    AskL -- 跳過 --> Next
    AskL -- 結束 --> Dispatch
    Landed -- 否 --> Ladder{強制層級篩選<br/>L1–L3 或 L4?}
    Ladder -- L1–L3 --> AskE[AskUserQuestion:<br/>記成強制候選 / 改走 skill<br/>/ 修改 / 跳過 / 結束]
    AskE -- 修改 --> AskE
    AskE -- 改走 skill --> Ask
    AskE -- 記成強制候選 --> Manifest
    AskE -- 跳過 --> Next
    AskE -- 結束 --> Dispatch
    Ladder -- L4 --> Ask[AskUserQuestion:<br/>新建 / 併進 / 修改<br/>/ 跳過 / 結束]
    Ask -- 修改 --> Ask
    Ask -- 跳過 --> Next
    Ask -- 新建 / 併進 --> Manifest[(記進批次清單<br/>先不寫檔)]
    Manifest --> Next
    Ask -- 結束 --> Dispatch
    Next -- 否 --> Dispatch{manifest 有<br/>skill 項?}
    Dispatch -- 否 --> Mark
    Dispatch -- 是 --> Anon[🎀 愛音批次寫 skill<br/>Add New Skill Checklist<br/>+ 🟡 爽世輕量 review]
    Anon --> Verify{validator +<br/>mkdocs strict 綠?}
    Verify -- 否 --> FixSkill[愛音重修<br/>orchestrator 不動記憶層] --> Verify
    Verify -- 是 --> Mark[orchestrator 處理來源記憶<br/>退役 / 降級指針 / 標記強制候選]
    Mark --> Summary([印 summary:<br/>畢業 K 筆、強制候選 J 筆])
```

{% include-markdown "../../commands/crystallize.md" start="<!-- mkdocs-include-start -->" %}
