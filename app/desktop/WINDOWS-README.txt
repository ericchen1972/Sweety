Sweety — Windows x64 免安裝版

1. 保留完整的 Sweety 資料夾，雙擊 Sweety.exe。若取得的是 ZIP，請先完整解壓縮。
2. 首次使用時按「顯示 QR Code」，用手機 LINE 掃描並確認登入。
   若畫面顯示驗證碼，請在手機上輸入。登入成功後按「下一步」。
3. Sweety 會自動偵測 Windows 版 ChatGPT 內建的 Codex。偵測成功時不必另裝 Codex CLI，請依提示登入 ChatGPT。
   下拉選單會顯示本機 Codex 提供的模型，首次設定時會選取標有「預設」的模型。
   選擇 API Key 和服務商後，Sweety 會從官網讀取模型清單。無須先填金鑰，也可手動輸入模型名稱。
4. 使用 API 時，請先輸入該服務商的金鑰。按「下一步」測試所選模型。收到有效的 AI 回覆後，Sweety 才會開啟主面板和管理頁面。
   之後每次啟動都會檢查 LINE 和所選的 AI。檢查失敗時會回到設定畫面。
   AI 測試會使用少量額度，只傳送固定測試文字。
5. 在管理頁面選取對象，再按「開始」啟動監控。若管理頁面未開啟，請按「開啟管理介面」。
   關閉瀏覽器後 Sweety 會繼續執行。要退出時，請按「結束」或關閉控制視窗。

不需另裝 Python、Node.js 或 LINE 桌面版。首次使用需連上網路並登入 LINE。
登入與設定保存在 %USERPROFILE%\.sweety，移除程式資料夾不會刪除設定。
登入加密金鑰保存在目前 Windows 使用者的憑證管理員，不可複製至其他電腦使用。
正式版預設關閉診斷日誌。
啟用診斷時，日誌會寫入 %USERPROFILE%\.sweety\logs\sweety.log。
分享診斷資訊前請先檢查，避免分享私密對話或 API Key。

此程式未經數位簽署，Windows 可能顯示發行者無法辨識。請確認下載來源。

Sweety for Windows x64

Extract the entire folder and run Sweety.exe. Python and Node are bundled.
Sign in to LINE with your phone, then choose ChatGPT or an OpenAI or Agnes AI API key.
Sweety detects the Codex runtime included with ChatGPT for Windows. If detected, no separate Codex CLI is needed.
The model list comes from local Codex and initially selects its default model.
For API providers, Sweety loads models from sweety.tw without sending your key.
Enter a key if using an API provider. Select Next to test the model you chose.
Each launch checks LINE and sends a small test request to the selected AI provider.
Setup opens again if either check fails. The test uses no LINE messages.
Select contacts in the dashboard, then start monitoring from the control window.
Closing the browser keeps Sweety running. Close the control window to quit.
User data stays in %USERPROFILE%\.sweety.
This application is unsigned. Diagnostic logging is disabled by default.
