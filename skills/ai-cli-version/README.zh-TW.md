# ai-cli-version

要一次安裝三個 skills 並透過工具管理更新，請參考[安裝 Jeinn 插件](../../README.zh-TW.md#安裝-jeinn-插件)。本頁說明獨立安裝方式。

> 中文版。英文版 [README.md](README.md) 為準，本檔為對照翻譯，兩邊同步更新。

一份報表看你的 Claude Code、Codex、Grok Build、Muse Code、Antigravity CLI 是不是最新版 —— 你目前的版本和安裝時間，
以及最新版本和發佈時間。

HTML 報表支援英文與繁體中文。點主題選單旁的地球按鈕切換語言；預設依瀏覽器語言，並記住你的選擇。

版本檢查永遠是唯讀的。有任一 CLI 不是最新版時，在 HTML 報表上按 **Update** / **Update all**
更新，agent 不會在對話框裡詢問。只有沒有本機網頁可用（Markdown 輸出，或本機服務起不來）時，
才會提供 `y`（更新全部過期 CLI）或 `Esc`（全部跳過）。

可在 Claude Code、Codex CLI、Grok Build，以及任何讀 `SKILL.md` 慣例的 agent 使用，
不綁定特定 host。

> **目前已在 Windows 與 macOS 上測過，Linux 尚未測試。** 程式有 Linux 的處理，安裝路徑
> 也對照過各家安裝腳本，但尚未在 Linux 上實際執行。如果出錯，請附上 `./run.sh` 的輸出
> 開 issue。

## 安裝前必讀

### 1. Python 3.9 以上

只用標準函式庫，不需要 `pip install`，不需要虛擬環境。

```bash
python --version     # 或: python3 --version   /   py --version  (Windows)
```

Windows 上請避開 `python3` 這個別名：它常常是 Microsoft Store 的 stub，執行後會跳出
商店頁面而不是跑程式。

macOS 的 `/usr/bin/python3`（3.9）來自 Xcode Command Line Tools；沒裝的話，第一次執行會跳出
安裝視窗。Homebrew 的 `python3` 也可以。如果 Python 是從 python.org 裝的，請先執行一次它附的
`Install Certificates.command` —— 沒跑的話所有 HTTPS 請求都會出現 `CERTIFICATE_VERIFY_FAILED`，
每個工具都顯示 `check failed`。

### 2. 你想檢查的 CLI

| 工具 | CLI |
|---|---|
| Claude Code | `claude` |
| Codex | `codex` |
| Grok Build | `grok` |
| Muse Code | `muse` |
| Antigravity CLI | `~/.gemini/bin/agy` |

**五個不必裝滿。** 沒裝的工具會印 `not installed`，其他照常執行。讀取版本不需要登入。

### 3. 網路與 subprocess 權限

這個 skill 會執行上面的 CLI，並對 `registry.npmjs.org`、`api.github.com`、`api.meta.ai`
以及 `run.app` 上的 Antigravity CLI auto-updater 發 HTTPS 請求，另外會對
`raw.githubusercontent.com` 發一次請求，檢查 skill 本身有沒有新版。
**不需要 npm 或 Node.js** —— 直接查 npm registry。

## 安裝

安裝器需要 Node.js 22.20+ 與 npm；skill 與自動更新器執行時只需要 Python。
一次安裝給三個工具：

```bash
npx skills add Jeinn-co/agent-skills -g --skill ai-cli-version -a codex claude-code antigravity-cli -y
```

`-a` 只保留你使用的工具，需要 Grok 時加入 `grok`；不加 `-g` 則安裝到目前專案。
預設共用模式將一份實體檔案放在 `~/.agents/skills/`，再接到各工具入口。
Codex 直接讀取；Claude Code 使用 `~/.claude/skills/`（或 `$CLAUDE_CONFIG_DIR/skills/`），
Antigravity CLI 使用 `~/.gemini/config/skills/`，不需要發布者本機的連結。
無法建立共用連結時可用 `--copy`，每份副本仍包含完整資源。

沒有 Node/npm 時，請複製整個 skill 目錄，保留腳本、assets、locales、data 與 references。
不要將本機 symlink 提交到 repo。macOS/Linux 的報表啟動檔若遺失可執行權限，
可用 `sh run.sh`。執行時使用你自己的工具與帳號；缺少先決條件會明確回報，
不會借用發布者的設定。若沒有出現 skill，請開新對話或重新啟動工具。

## 更新

```bash
npx skills update ai-cli-version -g -y    # global 安裝
npx skills update ai-cli-version -p -y    # project 安裝
```

呼叫時的 Python 更新器也支援手動複製的 skill，不需要安裝紀錄。

## 使用

把 skill 名稱當 slash command 輸入：

    /ai-cli-version

或直接問 ——「CLI 是最新版嗎？」、「檢查更新」、「這版 Codex 什麼時候發佈的？」。每次都即時查詢，
沒有快取也沒有參數。有一個以上版本過期時，在報表網頁上按按鈕更新。沒有本機網頁時，
agent 才會等你明確輸入 `y` 再執行更新；輸入 `Esc` 則不變更任何 CLI。

在 agent 外面執行時，先切到已安裝的 `ai-cli-version` 目錄 —— 例如
`~/.claude/skills/ai-cli-version` —— 再用對應平台的啟動方式：

```bash
./run.sh          # macOS 或 Linux（如果執行權限不見了，改用 `sh run.sh`）
py -3 run.py      # Windows；沒有 `py` 就用 `python run.py`
```

加上 `--version` 會只印出 skill 版本。在 agent 外面執行時看到的是原始的 tab 分隔輸出，
不是排好版的報表。

選定的工具（沒用 `setup` 縮小範圍時就是全部）會**並行查詢**，每家有 **20 秒總上限**，包含 CLI 啟動與所有網路請求。
超時會停止該查詢與它啟動的 CLI 子程序，不重試、不拖住其他家；報表仍維持固定順序。
查詢階段不會執行更新程式。

**語言。** 公開說明以英文為準，腳本的資料與狀態訊息使用英文。在 agent 裡，使用者明確指定
報表語言時優先採用該語言；否則可依 host 提供的電腦偏好語言輸出，沒有資訊時報表與更新選項
使用英文。單獨輸入 `/ai-cli-version` 不沿用先前對話語言。腳本本身不偵測作業系統顯示語言，
也不翻譯原始輸出。工具名稱、版本、日期、指令及錯誤代碼維持原樣，更新按鍵仍是 `y` 和 `Esc`。

### 在瀏覽器裡刷新

報表是 HTML 時，`/ai-cli-version` 會在背景啟動一個本機小服務（`run.py --serve`，只用
Python 標準函式庫），改開 `http://127.0.0.1:47822/`，不再開檔案：

- 按 **Refresh** 會先把每一列換成 skeleton，再為每個工具各發一個請求：哪個工具先回應就先填上，
  彼此不等待。頁面上每次檢查最多等 **90 秒**，不是 20 秒。失敗的列會就地顯示錯誤，不會把舊版本
  當成最新。重新載入會以目前模板呈現已保存資料並保留擷取時間；逾時項目仍依下述規則自動重試。
- 對話報表裡超過 20 秒而逾時的列，在頁面開啟時會以 skeleton 顯示並用 90 秒上限重新檢查。
- 有更新的那一列會出現 **Update** 按鈕；兩個以上時，上方會有 **Update all (N)**：
  - 按某一列的 **Update** 只更新那一個工具。**Update all** 會把所有有更新的工具排入佇列，
    一次跑一個；其中一個失敗也不影響其他。
  - 更新程式執行中，該列顯示已經過的秒數和更新程式自己最新的一行輸出（更新程式都不提供百分比）。
  - 更新進行中只能取消。排隊中的那一列，按鈕會變成 `Queued · Cancel`，按下去只把那個工具
    移出佇列；上方按鈕會變成 `Cancel queued (N)`，按下去會取消所有還沒開始的工具。正在跑的
    那一列、其他列和 Refresh 在佇列結束前都停用。
  - 已經在跑的那一個一定會跑完，因為安裝程式中途被停掉可能留下壞掉的安裝。佇列只存在那個
    瀏覽器分頁裡：重新整理頁面會取消還沒開始的工具。
  - 每跑完一個，服務只重新檢查那個工具，頁面也只換掉那一列（顯示 `Updated just now`，
    或錯誤訊息加 **Retry** 按鈕），報表其他部分不動。
  - 頁面只送工具名稱。服務會先重新檢查該工具，已是最新就不動作，否則用跟 `update_cmd`
    相同的更新程式執行，而且不經過 shell（Windows 上會把 `System32` 放在 PATH 最前面，
    讓 Codex 安裝程式用到 Windows 自己的 `tar`）。有本機網頁時，agent 不會再問 `y` / `Esc`。
  - Codex 那一列也會檢查背景的 app-server daemon；`codex update` 不會更新它，舊版 daemon
    會被拒用新模型。daemon 落後時該列顯示 `daemon <版本>`，更新時也會執行
    `codex app-server daemon update`。
- `Updated MM-DD HH:MM:SS` 是畫面上這份報表寫入的時間。
- **Auto / Light / Dark** 切換配色；Auto 跟著系統，選擇會記在該瀏覽器。
- 服務只聽 127.0.0.1，拒絕其他主機名稱與其他網站嵌入，只有帶自訂 header 的請求才會檢查或更新。

報表跑完後服務會繼續執行，之後的報表會沿用它。要停掉就結束它的 Python 程序，也就是
執行 `run.py --serve --no-open` 的那一個。在終端機執行 `run.py --serve` 只有在服務還沒在跑時
才會在前景啟動（按 Ctrl+C 停止）；已經有服務在跑時，它只會說明後就結束。同一份 skill
更新後留下的舊版服務會被停掉換新。port 47822 被佔用、或被另一份 skill 的服務佔住時，
報表照舊開檔案，並說明為什麼不能用 Refresh。
已在 Windows 11 測過，Windows 上服務不會開視窗；macOS 尚未測試。

## 輸出範例

`/ai-cli-version` 的示範資料 —— 五個 CLI 都檢查過，其中兩個有更新。預設會在瀏覽器打開
HTML 報表（Tailwind Slate 配色、深淺色模式），由 Python 產生、不耗模型 token。下圖是本機頁面，
可以看到 Update 按鈕、Update all、Refresh 和主題切換：

![ai-cli-version 報表](images/demo.png)

實際執行，按下 Claude Code 那列的 **Update** 後正在更新：

![ai-cli-version 更新中](images/updating.png)

每一列顯示你裝的版本與安裝時間、最新版本與發佈時間、狀態標籤（`up to date`，或 `update`
加上更新指令），以及更新 channel。Grok Build 的發佈時間來自第三方鏡像，所以加上 `≤` 和
`*` 註腳。Antigravity 有官方 GitHub 發布時間時就會顯示，Muse Code 的發布時間一律是 `?`。頁面最後附
[AI Model Compare](https://jeinn-co.github.io/ai-model-compare/) 的連結。

對話框裡只顯示摘要和報表連結，要不要更新在網頁上決定：

> **→ 2 updates available:** Claude Code, Muse Code.
>
> **Report:** Open the HTML report

全部都是最新版時，摘要顯示 **All up to date**。對話框的更新選項
`**現在更新 2 個過期的 CLI？** [y] 全部更新 · [Esc] 跳過` 只在網頁無法提供時出現。`setup` 可以把輸出改成
Markdown，agent 會直接在對話框裡顯示同一張表，不開網頁。

這幾行由 launcher 自己印出（`### SUMMARY`），agent 只照抄，載入的 `SKILL.md` 也很短。

### Skill 更新

每次呼叫時，agent 先執行 `run.py --update-skill`。GitHub `main` 有新版就自動下載
並安裝，再重新讀取 `SKILL.md`、繼續原本工作；skill 更新不再詢問 y/n。
共用 Python 更新器只替換目前的安裝目錄，手動複製的副本也適用，不需要 Node/npm
或安裝紀錄。下載內容先驗證完整性，替換失敗會還原舊副本；skill 目錄外的使用者
設定不會改動，開發用 checkout 不會被覆寫。失敗時列出原因與本機版本，舊版可用就直接繼續原本工作，不詢問、不等待；只有沒有可用本機版本時才停止。
只查不更新可執行 `run.py --check-skill`。Provider CLI 更新與登入仍依原本流程確認。

### 設定要檢查哪些 CLI

    /ai-cli-version setup

setup 先顯示目前設定，問**保留**或**修改**。選**修改**後，只列這台電腦已安裝的 CLI：
支援多選的 host 使用勾選清單，超出選項上限時分頁；其他 host 在一般對話中顯示**編號清單**，
每行一個 CLI 與目前狀態，再用簡短輸入框詢問要保留的編號（例如 `1,2`）。清單不塞進問題標題，
避免換行被擠成一段。也接受 CLI 名稱、`keep` 或 `all`；中途取消不會更改原設定。輸出格式（HTML 或 Markdown）也用同樣方式問。設定存在 `~/.config/ai-cli-version/config.json`，
更新 skill 也不會被蓋掉。之後的檢查會跳過沒選的工具，並列在 `Not checked (setup): …`。
全部勾選就回到預設。在 agent 外面：`run.py --show-tools`、`run.py --set-tools claude,codex,grok`、
`run.py --set-tools all`、`run.py --set-output html|md`。

這個選項只會在 agent 裡出現。單獨執行 `run.py` / `run.sh` 永遠只檢查，仍會輸出原始報表資料，
也不會接受更新選項。

## 每個數值的來源

| 工具 | 本機版本 | 安裝時間 | 最新版本 | 發佈時間 |
|---|---|---|---|---|
| Claude Code | `claude --version` | `~/.local/share/claude/versions/<本機版本>` | npm registry，dist-tag = `settings.json` 的 `autoUpdatesChannel`（預設 `latest`） | npm 發佈時間 |
| Codex | `codex --version` | `$CODEX_HOME/packages/standalone/releases/<本機版本>-*` | npm registry，`@openai/codex` 的 `latest` | npm 發佈時間 |
| Grok Build | `grok update --check --json` | `~/.grok/downloads/grok-<本機版本>-*` | 同一個指令 | `timoteuszelle/x.ai-grok` 的 GitHub release（近似值） |
| Muse Code | `muse --version` | `muse` launcher 旁邊的 `muse-bin-<本機版本>*` | `https://api.meta.ai/muse-code/channels/<channel>`（公開，就是 launcher 讀的那個檔） | 無（`?`） |
| Antigravity CLI | `~/.gemini/bin/agy --version` | `agy` 執行檔本身 | CLI 自己的 auto-updater（`antigravity-cli-auto-updater-….run.app`）上的 `Stable Version` | 同版本的官方 GitHub 發布時間，查不到時顯示 `?` |

`settings.json` 從 `$CLAUDE_CONFIG_DIR` 讀，沒設就讀 `~/.claude`。`$CODEX_HOME` 預設是
`~/.codex`。如果安裝時間的路徑不存在 —— 例如 npm 或 Homebrew 安裝，或是 macOS/Linux 的
Grok installer 把檔案存成不含版號的 `~/.grok/downloads/grok-<platform>` —— 就改看指令背後
實際的執行檔。

為什麼不用 CLI 自己的更新指令：`claude update` 和 `codex update` 會直接安裝，沒有只檢查
的選項。`grok update --check` 有，所以 Grok 用它。Muse 完全沒有更新子指令：它的
launcher 每次執行都會在背景自我更新。檢查時設 `MUSE_NO_AUTO_UPDATE=1` 保持唯讀；提供的
更新指令設 `MUSE_SYNC_UPDATE=1`，讓 launcher 立刻更新。

## 限制與已知問題

**Grok 的發佈時間是近似值。** 官方 changelog `x.ai/build/changelog` 對腳本請求回 403，
`grok update --check --json` 也沒有日期。這裡的時間來自第三方的 NixOS 套件：它偵測到
Grok Build 新版時會發 GitHub release，所以官方發佈時間*不晚於*這個時間。如果那個 mirror
停止更新，Grok 的發佈時間會顯示 `?`。

**Muse 沒有發佈時間。** channel manifest 只有版本、沒有日期，所以 Muse 的發佈時間一律
顯示 `?`。channel 取 `$MUSE_CHANNEL`，沒設就讀 launcher 旁邊的 `.muse-channel`，再沒有就是
`muse-stable`。

**Antigravity 跑的是 `~/.gemini/bin/agy`，絕不是 PATH 上的 `agy`。** Antigravity IDE
會裝一個同名的編輯器啟動器，跑它會打開視窗，所以更新指令一律寫完整路徑
`~/.gemini/bin/agy update`。auto-updater 提供穩定版和推送進度。報表讀取同版本的
[官方 GitHub 發布紀錄](https://github.com/google-antigravity/antigravity-cli/releases)中的
`published_at`，查不到時顯示 `?`。這個 CLI 啟動時也會自己更新，所以檢查時用
`AGY_CLI_DISABLE_AUTO_UPDATE=1` 執行 `agy --version`，保持唯讀。

**假設原生版跟 npm 同步。** Claude Code 和 Codex 的原生安裝版不是透過 npm 發佈的。這個
skill 假設原生版的版號跟 npm 套件一致；驗證時版號確實相同，但沒有官方文件說明這一點。

**安裝時間取決於檔案系統。** Windows 和 macOS 會記錄資料夾建立時間。Linux 無法從 Python
取得建立時間，所以改用資料夾的修改時間，可能比實際安裝時間晚。早於 2015 年的時間戳一律捨棄。

**安裝時間的路徑是各家目前的原生安裝結構。** 如果路徑改變，skill 會改看實際的執行檔，
準確度可能下降。

**更新指令只在原生安裝版上驗證過。** 列出的是 CLI 自己的更新指令。如果你是用 Homebrew 或 npm
安裝，用同一個套件管理工具更新（`brew upgrade`、`npm install -g`）比較保險。

**下載量。** `@openai/codex` 的 npm registry 文件約 14 MB（列出所有版本），每次執行約需一兩秒。

**平台涵蓋範圍。** 唯讀查詢與原生 CLI 更新流程曾在 Windows、macOS 驗證；Muse 涵蓋 Windows，Antigravity 涵蓋 macOS。尚未涵蓋 Linux。


## 報表資源

介面文字放在 `locales/en.json`、`locales/zh-TW.json`，共用控制項放在
`locales/common/`。HTML 產生器與瀏覽器動態控制項使用相同字典。i18next 27.1.1
及 MIT 授權檔放在 `assets/`，輸出的 HTML 會內嵌離線切換語言所需的資源。
報表輔助程式、工具列與產品圖示由專案的 `shared/` 分發，獨立安裝此 skill
不需要其他 skill、npm install 或 CDN 連線。
畫面模板是 `templates/report.html`；重新整理、主題與更新佇列的瀏覽器行為集中在
`assets/report.js`，工具列樣式是 `assets/toolbar.css`。
Python 檔案保留版本查詢、伺服器與更新流程。

## 授權

MIT
