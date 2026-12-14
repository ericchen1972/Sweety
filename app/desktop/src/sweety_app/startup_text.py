"""Copy shared by both native startup windows."""
from .panel_text import _supported_locale

_TEXT = {
    'starting': ('正在啟動 Sweety…', 'Starting Sweety…', 'Sweety を起動中…'),
    'restore': ('正在檢查 LINE 登入狀態…', 'Checking LINE sign-in…', 'LINE ログインを確認中…'),
    'test': ('正在測試 AI 連線…', 'Testing the AI connection…', 'AI 接続をテスト中…'),
    'setup': ('初始設定', 'Setup', '初期設定'),
    'line': ('登入 LINE', 'Sign in to LINE', 'LINE にログイン'),
    'ai': ('選擇 AI', 'Choose AI', 'AI を選択'),
    'line_hint': ('用手機 LINE 掃描 QR Code，並在手機上確認登入。', 'Scan the QR code with LINE on your phone and approve sign-in.', 'スマートフォンの LINE で QR コードを読み取り、ログインを承認してください。'),
    'qr': ('顯示 QR Code', 'Show QR code', 'QR コードを表示'),
    'retry': ('重新登入', 'Try again', '再ログイン'),
    'connecting': ('正在連線到 LINE…', 'Connecting to LINE…', 'LINE に接続中…'),
    'pin': ('請在手機 LINE 輸入驗證碼', 'Enter this code in LINE on your phone', 'スマートフォンの LINE に確認コードを入力'),
    'connected': ('LINE 已登入', 'Signed in to LINE', 'LINE ログイン済み'),
    'expired': ('QR Code 已過期，請重新登入。', 'QR code expired. Please try again.', 'QR コードの有効期限が切れました。'),
    'login_failed': ('LINE 登入未完成，請檢查網路和手機上的登入提示。', 'Check your connection and the login prompt on your phone.', '接続とスマートフォンのログイン通知を確認してください。'),
    'restore_failed': ('無法恢復上次的 LINE 登入，請重新登入。', 'Could not restore LINE. Please sign in again.', 'LINE に再ログインしてください。'),
    'next': ('下一步', 'Next', '次へ'),
    'back': ('上一步', 'Back', '戻る'),
    'check_hint': ('按「下一步」測試所選模型。測試可能使用少量額度。', 'Next tests the model and may use a small amount of quota.', '「次へ」で接続をテストします。少量の利用枠を消費する場合があります。'),
    'service': ('服務商', 'Provider', 'プロバイダー'),
    'model': ('模型', 'Model', 'モデル'),
    'models_refresh': ('更新清單', 'Refresh', '一覧更新'),
    'suggested': ('官網暫時無法連線，顯示內建清單。', 'Website unavailable. Showing built-in models.', '接続できないため内蔵リストを表示しています。'),
    'loading': ('正在從 Sweety 官網取得模型清單…', 'Loading models from Sweety…', 'Sweety からモデルを取得中…'),
    'live': ('官網模型清單已更新，也可手動輸入。', 'Models loaded from Sweety. You can also type a name.', 'Sweety の一覧を取得しました。手動入力もできます。'),
    'cached': ('官網暫時無法連線，顯示上次取得的清單。', 'Website unavailable. Showing the last saved list.', '接続できないため前回のリストを表示しています。'),
    'codex_hint': ('如果您有安裝 ChatGPT 桌面版，即可使用 ChatGPT 訂閱或免費額度，無需輸入 API 金鑰。', 'With the ChatGPT desktop app, you can use your subscription or free allowance without an API key.', 'ChatGPT デスクトップ版をインストール済みなら、API キーなしで有料プランの利用枠や無料枠を使えます。'),
    'model_default': ('預設', 'Default', '既定'),
    'codex_model_changed': ('原模型已無法使用，請確認新模型再測試。', 'Previous model unavailable. Confirm a new one and test again.', '以前のモデルが使えません。新しいモデルを確認して再テストしてください。'),
    'codex_ready': ('已偵測到 ChatGPT 帳號', 'ChatGPT account detected', 'ChatGPT アカウントを検出しました'),
    'codex_login_required': ('已偵測到 Codex，請先登入 ChatGPT。', 'Codex detected. Sign in to ChatGPT.', 'Codex を検出しました。ChatGPT にログインしてください。'),
    'codex_not_installed': ('未偵測到可用的 Codex，請使用 API Key。', 'No compatible Codex detected. Use an API key.', '利用可能な Codex が見つかりません。API キーを使用してください。'),
    'codex_pending': ('請在瀏覽器完成登入。', 'Complete sign-in in your browser.', 'ブラウザーでログインしてください。'),
    'codex_checking': ('正在偵測 ChatGPT…', 'Checking ChatGPT…', 'ChatGPT を確認中…'),
    'sign_in': ('登入 ChatGPT', 'Sign in to ChatGPT', 'ChatGPT にログイン'),
    'refresh': ('重新偵測', 'Check again', '再確認'),
    'codex_model_unavailable': ('找不到可用的 ChatGPT 模型，請檢查帳號或更新 App。', 'No available model. Check your account or update Codex.', '利用可能なモデルがありません。アカウントを確認してください。'),
    'codex_failed': ('ChatGPT 未回應，請檢查登入狀態或改用 API Key。', 'ChatGPT did not respond. Check sign-in or use an API key.', 'ChatGPT に接続できません。ログインを確認してください。'),
    'api_required': ('請輸入 API Key 和模型名稱。', 'Enter an API key and model name.', 'API Key とモデル名を入力してください。'),
    'api_failed': ('測試失敗，請檢查 API Key、模型名稱和網路連線。', 'Check the API key, model name and network connection.', 'API Key、モデル名と接続を確認してください。'),
    'timeout': ('連線逾時，請檢查網路後重試。', 'Connection timed out. Please try again.', '接続がタイムアウトしました。再試行してください。'),
    'rate_limited': ('已達使用上限，請稍後再試或更換服務。', 'Usage limit reached. Try later or switch providers.', '利用上限に達しました。後でもう一度お試しください。'),
    'save_failed': ('無法儲存設定，請檢查磁碟空間後重試。', 'Cannot save settings. Check disk space and retry.', '設定を保存できません。空き容量を確認してください。'),
    'startup_failed': ('啟動失敗，請確認 Sweety 沒有重複開啟。', 'Could not start. Check for another copy of Sweety.', '起動できません。Sweety が既に起動していないか確認してください。'),
}


def startup_copy(locale):
    index = ('zh-TW', 'en', 'ja').index(_supported_locale(locale))
    strings = {key: values[index] for key, values in _TEXT.items()}
    for prefix in ('codex_', 'api_'):
        for suffix in ('timeout', 'rate_limited'):
            strings[prefix + suffix] = strings[suffix]
    return strings


def line_message(flow):
    status = flow.line_status.get('status')
    if flow.error:
        return flow.error
    if status == 'error':
        return 'login_failed'
    if flow.busy == 'login':
        return 'connecting'
    return status if status in ('connecting', 'pin', 'connected', 'expired') else 'line_hint'


def chatgpt_message(flow):
    if flow.busy in ('auth', 'status'):
        return 'codex_checking'
    if flow.codex_status.get('loginPending'):
        return 'codex_pending'
    if flow.codex_status.get('ready'):
        return 'codex_ready' if flow.codex_models else 'codex_model_unavailable'
    if flow.codex_status.get('status') == 'codex_model_unavailable':
        return 'codex_model_unavailable'
    if flow.codex_status.get('status') == 'codex_login_required':
        return 'codex_login_required'
    return 'codex_failed'


def codex_model_labels(flow, copy):
    default = flow.codex_status['defaultModel']
    return [f"{model} ({copy['model_default']})" if model == default else model
            for model in flow.codex_models]
