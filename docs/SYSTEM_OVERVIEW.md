# 系統架構與資料設計

## 目標

集中掌握企業各部門的 AI Agent、負責人、使用資源、版本與審查紀錄。中央負責治理；部門負責業務。系統只模擬治理，不執行 AI 或部署版本。

```mermaid
flowchart TD
  U[瀏覽器 HTML CSS] --> URL[config/urls.py 與 agents/urls.py]
  URL --> V[agents/views.py 核心生命週期]
  URL --> G[agents/governance_views.py 資源與治理]
  V --> F[forms.py 與 resource_logic.py]
  G --> M[accounts/models.py 與 agents/models.py]
  F --> M
  V --> M
  M --> DB[(SQLite db.sqlite3)]
  V --> T[Django Templates]
  G --> T
  T --> U
```

## 權限矩陣

| 操作 | 成員 | 負責主管 | 中央 |
|---|---|---|---|
| 查看 Agent | 同部門 | 同部門 | 跨部門；未送審內容不展示 |
| 新增 Agent／建立新版本／改名稱 | 否 | 建立時可指定部門主管；建立後僅負責主管可操作 | 否 |
| 編輯草稿 | 同部門 | 自己負責 | 否 |
| 登錄、編輯資源草稿 | 同部門 | 同部門 | 否 |
| 資源送審 | 否 | 同部門 | 否 |
| 資源核准／退回 | 否 | 否 | 是 |
| 新增測試報告 | 同部門 | 同部門 | 否 |
| 確認最新測試報告／送審版本 | 否 | 自己負責 | 否 |
| 版本核准／退回 | 否 | 否 | 是 |
| 提出改善建議 | 否 | 否 | 已送審／核准版本 |
| 查看改善建議 | 同部門 | 同部門 | 是 |
| 正式啟用及切換 | 否 | 自己負責 | 否 |
| 停用 | 否 | 自己負責 | 緊急停用 |
| Dashboard | 同部門 | 同部門 | 全企業 |

技術管理員：Django admin 維護組織、帳號與角色；業務模型在 admin 為唯讀。技術管理員是受信任的系統維護者，不是第四個業務角色。

## ERD（簡化；省略部分建立者、操作人員外鍵）

```mermaid
erDiagram
    DEPARTMENT ||--o{ USER : contains
    DEPARTMENT ||--o{ AGENT : owns
    USER ||--o{ AGENT : responsible
    AGENT ||--o{ AGENT_VERSION : versions
    DEPARTMENT ||--o{ RESOURCE : registers
    AGENT_VERSION }o--o{ RESOURCE : binds_approved
    RESOURCE ||--o{ RESOURCE_EVENT : audit
    AGENT_VERSION ||--o{ TEST_REPORT : evidence
    AGENT_VERSION ||--o{ REVIEW : decisions
    AGENT_VERSION ||--o{ IMPROVEMENT : source
    AGENT_VERSION |o--o{ IMPROVEMENT : target
    AGENT ||--o{ HISTORY : audit
```

| Model | 核心欄位及用途 |
|---|---|
| Department | name、code、is_active；組織範圍 |
| User | AbstractUser、role、department；身份與角色 |
| Agent | name、department、owner、operational_status、ever_activated；生命週期主體 |
| AgentVersion | version_number、purpose、resource_usage_reason、resources M:N、knowledge_bases/tools JSON、test_status、review_status、is_current；版本狀態及快照 |
| Resource | department、kind、name、description、status；獨立知識庫／工具 |
| ResourceEvent | resource、actor、action、old/new、reason、時間；資源稽核 |
| TestReport | version、tested_by、result、test_cases、remark、tested_at、is_confirmed、confirmed_by、confirmed_at；測試證據及負責主管確認 |
| Review | version、reviewer、decision、reason、reviewed_at；最後審查日取最新紀錄 |
| Improvement | source_version、target_version、reviewer、suggestion、priority、status；參考性建議，target_version、priority、status 為保留的相容欄位 |
| History | agent、changed_by、action、old/new、remark、created_at；重要操作歷史 |

## 狀態流程

```mermaid
flowchart TD
  R[資源草稿] --> RS[主管送審]
  RS --> RA[中央核准資源]
  RS -->|退回| R
  RA --> D[建立或維護 Agent 版本草稿]
  D --> X[同部門新增測試報告]
  X -->|失敗或未測| D
  X -->|最新報告由負責主管確認且通過| I[IN_REVIEW]
  I -->|退回並說明| D
  I -->|資料完整及資源核准| A[APPROVED]
  A -->|主管正式啟用| O[ACTIVE]
  O -->|建立下一版，舊版仍正式| D
  O -->|主管停用或中央緊急停用| Z[DISABLED]
  I -->|Agent 停用，撤回待審| Z
```

ReviewStatus: DRAFT / IN_REVIEW / APPROVED；TestStatus: NOT_TESTED / TESTING / PASSED / FAILED；OperationalStatus: NOT_LAUNCHED / ACTIVE / DISABLED。TESTING 為預留狀態，現行 UI 紀錄測試通過或失敗，未提供獨立執行中操作。

資料庫約束：Agent 名稱唯一；同 Agent 的版本號唯一；每個 Agent 至多一個 is_current=True；Resource 定義依部門、種類、名稱及說明唯一。交易可避免部分寫入；SQLite 不具 PostgreSQL 同等列鎖語意。

Dashboard 口徑：Agent 總數及三種互斥運作狀態；尚未啟用包含草稿、審查中及已核准但尚未正式啟用；待審案件分別計算 IN_REVIEW 的版本、知識庫及工具。部門表格按相同可見範圍統計，中央包含停用部門的歷史 Agent。
