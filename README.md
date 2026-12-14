# AI Agent Governance | AI Agent 治理管理平台

本專案為個人作品集中的企業 AI Agent 治理流程原型（MVP），示範 Agent 資料管理、版本管理、測試確認、中央審查、核准、正式啟用、停用及操作紀錄。

本系統管理的是 Agent 的治理資料與生命週期流程，**不會執行 AI 模型，也不串接正式 AI 平台、真實企業資料或付費 API**。所有資料均為虛構展示資料。

## 專案特色

- 以 Django MTV 架構實作角色、部門與負責人三層權限控制。
- 版本審查、測試狀態與 Agent 運作狀態分離，支援新舊版本並存及正式版本切換。
- 以 Django TestCase 建立 48 個自動化測試方法，涵蓋流程、權限、跨部門隔離及 CSRF。公開作品集版於 2026-12-14 在 Windows 本機重新驗證，48 項全部通過（4.219 秒）。
- 開發方式：個人需求分析、流程與資料設計、AI 輔助程式開發及除錯，搭配人工驗收與自動化測試。

[系統架構與 ERD](docs/SYSTEM_OVERVIEW.md) · [測試紀錄](docs/TEST_REPORT.md) · [安全與限制](docs/SECURITY_REVIEW.md)

## 系統展示 / Screenshots

### 治理儀表板 · Governance Dashboard
依角色與部門顯示納管總數、運作狀態及待審案件。

![治理儀表板](docs/screenshots/dashboard.png)

### 版本管理 · Version Management
展示 v1.0.0 為目前正式版本、v1.1.0 正在審查；新版不覆蓋舊版。

![版本管理](docs/screenshots/agent-detail.png)

### 中央審查 · Approval Workflow
中央檢視用途、資源與測試證據，決定核准或退回。

![中央審查](docs/screenshots/review-queue.png)

<details>
<summary>查看更多系統介面 / More screenshots</summary>

#### Agent 管理及搜尋
![Agent 管理列表](docs/screenshots/agent-list.png)

#### 新增 Agent
![新增 Agent](docs/screenshots/agent-create.png)

#### 知識庫與工具
![資源管理](docs/screenshots/resources.png)

#### 操作紀錄
![操作紀錄](docs/screenshots/audit-history.png)

#### 登入頁（本機虛構測試帳號提示）
![登入頁](docs/screenshots/login.png)

</details>

## 系統設計 / System Design

本專案以企業各部門分散管理 Agent 所衍生的版本、權限及審查追蹤問題為設計情境。採用 Django MTV 架構，以角色、部門與負責人分層控制資料存取，將核准與正式啟用分離。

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

### 治理流程

```mermaid
flowchart TD
    A[建立版本草稿] --> B[新增測試報告]
    B --> C{負責主管確認最新結果}
    C -->|未通過| A
    C -->|通過且資源符合規則| D[送交中央審查]
    D -->|退回| A
    D -->|核准| E[已核准版本]
    E --> F[負責主管正式啟用或切換版本]
    F --> G[正式版本標記]
```

### 角色權限摘要

| 操作 | 部門成員 | 部門主管 | 中央審查者 |
|---|---|---|---|
| 查看 Agent | 同部門 | 同部門 | 跨部門，未送審內容不展示 |
| 新增測試報告 | 同部門 | 同部門 | 否 |
| 確認測試、送審、正式啟用 | 否 | 自己負責的 Agent | 否 |
| 核准、退回版本 | 否 | 否 | 是 |

### 資料庫關聯圖（簡化 ERD）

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

詳細設計請參考 [系統架構文件](docs/SYSTEM_OVERVIEW.md)。

## 測試驗證 / Testing

2026-12-14，公開作品集版於 Windows 本機執行 `python manage.py test -v 2`，48 項測試全部通過，耗時 4.219 秒（單次本機測試結果）。

![48 項自動化測試結果](docs/screenshots/test-results.png)

測試涵蓋角色權限、跨部門隔離、版本流程、資源治理、CSRF 及操作紀錄。測試通過不等於 100% 程式碼覆蓋率或零漏洞。

## 1. 技術環境

- Python 3.12+
- Django 6.1.3
- SQLite
- Django Template、HTML、CSS


## 2. Windows CMD 安裝與啟動

下載或 clone 專案後，使用 CMD 進入 `ai-agent-governance` 根目錄（可用 `dir` 確認有 `manage.py`）。

```cmd
py -3.12 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_governance_demo
python manage.py check
python manage.py test -v 2
python manage.py runserver 127.0.0.1:8000
```

啟動後以瀏覽器開啟：

<http://127.0.0.1:8000/>

停止伺服器請回到 CMD 按 `Ctrl+C`。每次重新開啟 CMD，需再次啟動虛擬環境：

```cmd
.venv\Scripts\activate.bat
```

### macOS／Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_governance_demo
python manage.py check
python manage.py test -v 2
python manage.py runserver 127.0.0.1:8000
```

## 3. 本機展示帳號

執行 `seed_governance_demo` 後將建立以下虛構展示帳號。共用密碼為 `Aa12345678`，僅限本機 DEBUG 展示，禁止公開部署。原始資料庫、Session、帳號資料及本機密鑰不包含於此專案。

| 帳號 | 角色 | 展示用途 |
|---|---|---|
| `central_admin` | 中央審查者 | 跨部門待審案件、核准／退回及改善建議 |
| `mkt_manager` | 行銷部主管 | 負責行銷部 Agent |
| `mkt_manager2` | 行銷部主管 | 負責「市場資訊整理 Agent」，可展示同部門不同負責人權限 |
| `mkt_member` | 行銷部成員 | 維護部門草稿、登錄資源及新增測試報告 |
| `fin_manager` | 財務部主管 | 驗證跨部門資料隔離 |
| `hr_manager` | 人資部主管 | 驗證跨部門資料隔離 |
| `it_manager` | 資訊部主管 | 驗證跨部門資料隔離 |

如需技術管理員，另執行 `python manage.py createsuperuser` 並自行設定密碼，透過 `/admin/` 維護組織及帳號。


## 4. 主要功能

### 核心功能

- **Agent 資料管理：** 新增、查看及編輯 Agent 基本資料，包含名稱、用途、負責人、版本、知識庫／工具及測試狀態。
- **搜尋與篩選：** 支援依關鍵字、部門、運作狀態、版本及審查狀態查詢 Agent。
- **狀態管理：** 分別管理 Agent 版本審查狀態及整體運作狀態，支援草稿、審查中、已核准、正式啟用及停用等流程。
- **資料完整性檢查：** 核准前檢查 Agent 基本資料、負責人、資源及測試結果，不符合條件時阻止核准並顯示原因。
- **變更紀錄：** 記錄 Agent 重要操作、版本及狀態變更。

### 治理與權限設計

- **部門與角色權限管理：** 區分中央審查者、部門主管及部門成員，依角色及部門設定資料存取與操作權限。
- **Agent 負責人管理：** 建立 Agent 時可指定同部門負責主管，支援同部門不同主管分別負責不同 Agent。
- **版本管理：** 將 Agent 與版本分開管理，保留各版本用途、資源設定及審查紀錄。
- **知識庫與工具獨立治理：** 分別登錄、送審及核准，僅允許使用已核准資源綁定 Agent 版本。
- **測試報告管理：** 獨立建立測試報告，記錄測試案例、結果及備註，並由指定負責主管確認最新測試結果。
- **中央審查退回機制：** 中央審查者可核准或退回版本，部門修正後可重新送審。
- **核准與正式啟用分離：** 中央核准後，由 Agent 負責主管執行正式啟用。
- **版本切換機制：** 新版審查期間維持舊正式版本運作，待新版核准及啟用後再切換。
- **Agent 停用管理：** 支援部門主管一般停用及中央審查者緊急停用。
- **改善建議：** 中央審查者可提出改善建議，集中於改善建議區供部門參考。
- **操作紀錄：** 保留重要操作、操作人員、時間及異動內容。
- **治理儀表板（Dashboard）：** 依使用者角色及部門範圍呈現 Agent 納管狀態、待審案件及各部門統計。


## 5. 建議展示流程

1. 使用 `mkt_manager` 查看品牌文案治理相關 Agent 與版本。
2. 使用 `central_admin` 查看待審版本，示範中央核准或退回。
3. 切換回負責主管，正式啟用已核准版本，查看版本切換及操作紀錄。
4. 使用 `mkt_manager2` 查看「市場資訊整理 Agent」，展示同部門不同主管負責不同 Agent 的權限區隔。
5. 使用 `mkt_member` 示範部門成員可維護草稿及新增測試報告，但不能代替負責主管確認最新測試結果。
6. 使用其他部門主管帳號，驗證跨部門資料隔離。

## 6. 文件

- `docs/SYSTEM_OVERVIEW.md`：系統架構、角色權限矩陣、資料模型及狀態流程。
- `docs/TEST_REPORT.md`：功能驗收、測試範圍及測試結果。
- `docs/SECURITY_REVIEW.md`：安全控制、驗證範圍與已知限制。

## 7. 安全與已知限制

- 本專案為獨立個人作品集與本機展示用途，並非任何企業的官方產品，未設計為正式生產部署。
- 展示帳號使用共用測試密碼；請勿用於正式環境。
- 系統有 Django CSRF 防護、模板自動跳脫及伺服器端角色／部門／狀態檢查；這不代表已完成專業滲透測試或資安認證。
- 尚未完成第三方套件弱點掃描、正式環境部署驗證及高併發壓力測試。
- 系統未串接真實 AI 模型或外部 API，因此測試報告驗證的是治理流程，不代表模型輸出品質驗證。

## 8. 後續改善方向

- 新增審查結果及改善建議通知。
- 中央待審案件依部門分類。
- 設計跨部門資源共享授權規則，維持資料隔離。
- 正式部署前評估 PostgreSQL、併發測試及安全驗證。
