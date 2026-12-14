# Sweety 官網模型清單

桌面設定精靈和管理頁面都由 App 讀取 [公開 JSON](https://sweety.tw/sweety-models.json)。下載清單不需要使用者金鑰。設定精靈在使用者按下「下一步」後，才以選定的模型和金鑰直接向服務商測試。已完成設定的 App 仍會在啟動時檢查連線。

## 官網排程

- BOBO 上的 `sweety-models.timer` 每天按台北時間 00:17、06:17、12:17、18:17 執行。單元檔來源在 `app/tools/systemd/`。
- 將 `app/tools/publish_model_catalog.py` 安裝在 `/volume1/homes/Eric/.config/sweety-models/`。該目錄權限為 `0700`。同目錄的 `credentials.json` 由執行排程的帳號持有，權限為 `0600`，包含 `openai` 與 `agnes` 兩個字串欄位。金鑰僅保存在伺服器的私有目錄，請勿放入網站、原始碼或 App 建置包。
- 排程向兩家服務的 `/v1/models` 查詢，根據 `PUBLIC_NAMES` 篩選公開聊天模型。服務商新增命名方式時，檢查篩選規則與測試。官網可見的型號和使用者金鑰能使用的型號可能不同。
- 部署首頁時保留 `/volume1/sweety.tw/sweety-models.json`。檔案會整份替換，每家供應商各有一個 UTC 的 `updatedAt`。單一供應商更新失敗時保留該供應商上次的清單，服務回報失敗。第一次發布要等兩家都成功。官網無法連線時 App 依序使用上次有效的快取與內建建議。

## 驗證

更新私有金鑰或腳本後，在 BOBO 重新執行服務，檢查結果和兩個時間戳記。單元檔有異動時先執行 `systemctl daemon-reload` 並重新啟動計時器。

```sh
systemctl start sweety-models.service
systemctl show sweety-models.service -p Result -p ExecMainStatus
systemctl list-timers sweety-models.timer
curl -fsS https://sweety.tw/sweety-models.json
```

本機可用 `python -m pytest web/tests/test_model_catalog.py` 離線測試發布邏輯。
