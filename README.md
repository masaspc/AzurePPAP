# Secure Download for Azure

**PPAP対策 メール添付ファイル セキュアダウンロードシステム（Azure版）**

PPAP（Password付きZIPファイルをメールで送付する運用）対策として、メール添付ファイルを自動的にURLダウンロード方式に変換するシステムです。Azure PaaSサービスを活用し、インフラ管理の負荷を最小化しています。

## 目次

- [システム概要](#システム概要)
- [アーキテクチャ](#アーキテクチャ)
- [ConoHa VPS版との比較](#conoha-vps版との比較)
- [メール処理フロー](#メール処理フロー)
- [機能一覧](#機能一覧)
- [技術スタック](#技術スタック)
- [ディレクトリ構成](#ディレクトリ構成)
- [前提条件](#前提条件)
- [デプロイ手順](#デプロイ手順)
- [ローカル開発環境](#ローカル開発環境)
- [API リファレンス](#api-リファレンス)
- [運用手順](#運用手順)
- [データベース設計](#データベース設計)
- [セキュリティ](#セキュリティ)
- [コスト](#コスト)

---

## システム概要

社外宛てメールに添付ファイルがある場合、Exchange Online のメールフロールールで検知し、専用メールボックスにリダイレクトします。Azure Functions が Microsoft Graph API の Change Notifications（Webhook）で新着メールを検出し、添付ファイルを分離・Azure Blob Storage に暗号化保存し、ダウンロード用URLに置換した再構築メールを受信者へ送信します。

```
送信者 (Outlook)
    |
    v
Exchange Online --メールフロールール--> 専用メールボックス
                                         (ppap-processor@example.com)
                                              |
                                              v
                                    Graph API Change Notifications
                                              |
                                              v
                                    Azure Functions (メール処理)
                                    +- 添付ファイル分離
                                    +- AES-256暗号化
                                    +- Azure Blob Storage に保存
                                    +- URL付きメール再構築
                                              |
                                              v
                                    Graph API でメール送信
                                    +- 受信者へURL付きメール
                                    +- 認証コードメール（DL時）
                                              |
                                              v
                                    受信者がURLアクセス
                                    (Azure App Service / FastAPI)
                                    +- メアド入力 -> 認証コード受信
                                    +- コード入力 -> 認証完了
                                    +- ファイルダウンロード
```

## アーキテクチャ

### Azure構成図

```
                    Microsoft 365 / Exchange Online
                              |
                    メールフロールール
                    (添付付き社外宛てメール検知)
                              |
                              v
                    専用メールボックス
                    (ppap-processor@example.com)
                              |
                    Graph API Webhook通知
                              |
          +-------------------+-------------------+
          |                                       |
    [Azure Functions]                    [Azure App Service]
    (メール処理 / 定期タスク)            (FastAPI Web アプリ)
          |                                       |
          +-------------------+-------------------+
                              |
              +---------------+---------------+
              |               |               |
    [Azure Blob Storage] [Azure DB for   [Azure Key Vault]
    (暗号化ファイル保管)  PostgreSQL]    (シークレット管理)
                          Flexible Server
                              |
              +---------------+---------------+
              |                               |
    [Azure Front Door]              [Azure Monitor]
    (CDN + WAF + SSL)            (Application Insights)
              |
    [インターネット]
    (download.example.com)
```

### コンポーネント対応表

| 機能 | ConoHa VPS版 | Azure版 |
|------|-------------|---------|
| メール受信 | Postfix (SMTP) | Graph API Change Notifications + Azure Functions |
| Webアプリ | Gunicorn + FastAPI on VPS | Azure App Service (Linux) + FastAPI |
| データベース | PostgreSQL on VPS | Azure Database for PostgreSQL Flexible Server |
| ファイル保管 | ローカルディスク + lsyncd同期 | Azure Blob Storage (LRS/GRS) |
| ロードバランサー | ConoHa LB | Azure Front Door |
| SSL証明書 | Let's Encrypt + certbot | Azure Front Door マネージド証明書 |
| リバースプロキシ | Nginx | Azure App Service 組み込み |
| ファイアウォール | UFW + fail2ban | Azure WAF + App Service アクセス制限 |
| シークレット管理 | .env ファイル | Azure Key Vault |
| 定期タスク | cron | Azure Functions Timer Trigger |
| 監視 | 手動 + Teams Webhook | Azure Monitor + Application Insights |
| 冗長化 | Active-Active 2台 + Streaming Replication | Azure PaaS 組み込み冗長化 |

## ConoHa VPS版との比較

### メリット

| 項目 | 説明 |
|------|------|
| インフラ管理不要 | OS・ミドルウェアのパッチ適用、セキュリティ更新が不要 |
| Entra ID統合 | Managed Identity によるシームレスな認証（シークレット不要） |
| 自動スケール | App Service のスケールアウト/インが容易 |
| 組み込み冗長化 | PostgreSQL HA、Blob Storage GRS による自動冗長化 |
| 監視統合 | Application Insights による統合的な可観測性 |
| セキュリティ | Azure WAF、Private Endpoint、Key Vault による多層防御 |
| Postfix不要 | Graph API Webhook による直接的なメール処理 |
| lsyncd不要 | Blob Storage による自動的なファイル冗長化 |

### 注意点

| 項目 | 説明 |
|------|------|
| コスト | VPS版（約2,823円/月）より高くなる可能性がある（後述のコスト試算参照） |
| Azure知識 | Azure PaaS サービスの基本的な理解が必要 |
| ネットワーク | VNet統合、Private Endpoint の設計が必要 |

## メール処理フロー

### 送信側

1. 送信者が通常通りファイル添付メールをOutlookから送信
2. Exchange Onlineのメールフロールールで添付ファイル付き社外宛てメールを検知
3. 専用メールボックス（ppap-processor@example.com）にリダイレクト
4. Graph API Change Notifications が Azure Functions に Webhook 通知
5. Azure Functions がメールを Graph API 経由で取得
6. 添付ファイルを分離 → AES-256暗号化 → Azure Blob Storage に保管
7. ファイルごとにUUID v4ベースのダウンロードURLを生成
8. 元のメール本文を保持し、添付部分をダウンロードURL一覧に置換
9. Microsoft Graph APIで再構築メールを受信者に送信

### ダウンロード側

1. 受信者がURLにアクセス（Azure Front Door → App Service → FastAPI）
2. メールアドレスを入力（To/CC/BCCに含まれるアドレスのみ許可）
3. 6桁の認証コードがメールで届く（有効期限10分）
4. コードを入力 → 認証成功
5. ファイル一覧が表示され、ダウンロード可能に
6. 認証状態はCookieで14日間保持（再認証不要）

## 機能一覧

| 機能 | 説明 |
|------|------|
| 添付ファイル自動分離 | Graph API経由でメールから添付ファイルを検出し自動分離 |
| AES-256暗号化保存 | Fernet (AES-256-CBC) でファイルを暗号化してBlob Storageに保管 |
| メールアドレス認証 | 6桁ワンタイム認証コード（10分有効、5回失敗でロック） |
| Cookie認証保持 | 認証後14日間はCookieで再認証不要 |
| ダウンロード回数制限 | ファイルごとに最大10回（管理画面で変更可能） |
| 有効期限 | 送信から30日でURL無効化＋ファイル自動削除 |
| URL無効化（誤送信対策） | 送信者が即座にURLを無効化可能 |
| 送信者ダッシュボード | 送信履歴・DL状況・受信者別ログ |
| 管理者ダッシュボード | 全社統計・設定変更・除外ドメイン・監査ログ |
| 除外ドメイン | 特定ドメイン宛てはセキュアDL変換対象外に設定可能 |
| 監査ログ | 全操作を記録、CSV出力対応 |
| WAFによる保護 | Azure WAF によるレート制限・攻撃防御 |

## 技術スタック

| レイヤー | 技術 |
|---------|------|
| 言語 | Python 3.12 |
| Webフレームワーク | FastAPI 0.115+ |
| Webホスティング | Azure App Service (Linux, B1プラン) |
| サーバーレス | Azure Functions (Python v2, Consumption Plan) |
| データベース | Azure Database for PostgreSQL Flexible Server (Burstable B1ms) |
| ORM | SQLAlchemy (async) 2.0+ |
| マイグレーション | Alembic 1.13+ |
| テンプレート | Jinja2 + TailwindCSS |
| 暗号化 | cryptography (Fernet) |
| ファイル保管 | Azure Blob Storage |
| メール送信 | Microsoft Graph API (MSAL) |
| 認証 | Microsoft Entra ID (MSAL) + Managed Identity |
| シークレット管理 | Azure Key Vault |
| CDN + WAF | Azure Front Door |
| SSL | Azure Front Door マネージド証明書 |
| 監視 | Azure Monitor + Application Insights |
| IaC | Bicep |

## ディレクトリ構成

```
/
├── app/                            # FastAPI アプリケーション
│   ├── main.py                     #   エントリポイント
│   ├── config.py                   #   環境変数・Key Vault設定管理
│   ├── database.py                 #   DB接続・セッション管理
│   ├── models/                     #   SQLAlchemy モデル（9テーブル）
│   │   ├── transfer.py             #     送信履歴
│   │   ├── recipient.py            #     受信者
│   │   ├── attachment.py           #     添付ファイル
│   │   ├── auth_code.py            #     認証コード
│   │   ├── auth_session.py         #     認証セッション
│   │   ├── download_log.py         #     ダウンロードログ
│   │   ├── system_setting.py       #     システム設定
│   │   ├── excluded_domain.py      #     除外ドメイン
│   │   └── audit_log.py            #     監査ログ
│   ├── schemas/                    #   Pydantic バリデーション
│   ├── routers/                    #   APIルーター
│   │   ├── download.py             #     /d/ 受信者向け
│   │   ├── sender.py               #     /sender/ 送信者向け
│   │   ├── admin.py                #     /admin/ 管理者向け
│   │   └── internal.py             #     /internal/ 内部API
│   ├── services/                   #   ビジネスロジック
│   │   ├── email_processor.py      #     メール受信・分離・再構築
│   │   ├── blob_storage.py         #     Azure Blob Storage ファイル管理
│   │   ├── auth_service.py         #     認証コード生成・検証
│   │   ├── graph_api.py            #     Graph API メール送信
│   │   ├── notification.py         #     通知メール生成
│   │   └── cleanup.py              #     期限切れ自動削除
│   ├── middleware/
│   │   ├── rate_limiter.py         #     レート制限（WAF併用）
│   │   └── auth.py                 #     Entra ID認証
│   └── templates/                  #   Jinja2 HTMLテンプレート
├── functions/                      #   Azure Functions
│   ├── function_app.py             #     Functions エントリポイント
│   ├── mail_processor.py           #     Graph Webhook メール処理
│   ├── subscription_manager.py     #     Graph API サブスクリプション管理
│   └── cleanup_timer.py            #     期限切れ削除タイマー
├── infra/                          #   IaC (Bicep)
│   ├── main.bicep                  #     メインテンプレート
│   └── modules/                    #     モジュール群
│       ├── app-service.bicep
│       ├── postgresql.bicep
│       ├── storage.bicep
│       ├── functions.bicep
│       ├── keyvault.bicep
│       └── frontdoor.bicep
├── migrations/                     #   Alembic マイグレーション
│   ├── alembic.ini
│   ├── env.py
│   └── versions/
│       └── 001_initial.py
├── tests/                          #   テスト
├── .env.example                    #   環境変数テンプレート
├── Dockerfile                      #   App Service用
├── requirements.txt
└── pyproject.toml
```

## 前提条件

### Azureサブスクリプション

- Azure サブスクリプション（従量課金またはEnterprise Agreement）
- リソースグループ作成権限
- Azure CLI または Azure Portal へのアクセス

### Microsoft 365

- Microsoft 365 Business Standard 以上 / Exchange Online
- Microsoft Entra ID（旧 Azure AD）
- Azure ポータルでアプリ登録 × 2件（Graph API用 / Web認証用）
- メール処理用の共有メールボックスまたは専用ユーザーメールボックス

### ドメイン

- 独自ドメイン（例: `download.example.com`）のDNS設定権限

---

## デプロイ手順

### Step 1: Azure リソースのデプロイ（Bicep）

```bash
# Azure CLI ログイン
az login

# リソースグループ作成
az group create --name rg-secure-download --location japaneast

# Bicep デプロイ
az deployment group create \
    --resource-group rg-secure-download \
    --template-file infra/main.bicep \
    --parameters \
        portalDomain=download.example.com \
        administratorLogin=sdadmin \
        administratorPassword='YOUR_SECURE_PASSWORD'
```

デプロイされるリソース:
- Azure App Service (Linux, Python 3.12)
- Azure Database for PostgreSQL Flexible Server
- Azure Blob Storage (LRS)
- Azure Functions (Consumption Plan)
- Azure Key Vault
- Azure Front Door + WAF Policy
- Application Insights
- VNet + Private Endpoints

### Step 2: Microsoft Entra ID 設定

#### アプリ登録 1: Graph API用（メール送信 + メール読取）

1. Azure Portal > Microsoft Entra ID > アプリの登録 > 新規登録
2. 名前: `Secure Download - Graph API`
3. サポートされているアカウントの種類: この組織のアカウントのみ
4. APIのアクセス許可:
   - `Mail.Send` (アプリケーション) - メール送信
   - `Mail.Read` (アプリケーション) - メール読取（Webhook処理用）
   - `Mail.ReadWrite` (アプリケーション) - メール更新（処理済みマーク用）
5. 管理者の同意を付与
6. 証明書とシークレット > クライアントシークレットを作成
7. Key Vault にシークレットを登録

#### アプリ登録 2: Web認証用（送信者・管理者画面）

1. アプリの登録 > 新規登録
2. 名前: `Secure Download - Web`
3. リダイレクトURI: `https://download.example.com/auth/callback` (Web)
4. APIのアクセス許可:
   - `User.Read` (委任)
   - `GroupMember.Read.All` (委任) - 管理者グループ判定用
5. 証明書とシークレット > クライアントシークレットを作成
6. Key Vault にシークレットを登録

#### 管理者グループの設定

1. Entra ID > グループ > 新しいグループ
2. グループ名: `Secure Download Admins`
3. メンバー: システム管理者を追加
4. グループのオブジェクトIDを Key Vault に登録

### Step 3: Exchange Online 設定

#### 専用メールボックスの作成

```powershell
# Exchange Online PowerShell
# 共有メールボックスを作成
New-Mailbox -Shared -Name "PPAP Processor" -Alias "ppap-processor"
```

#### メールフロールールの作成

1. Exchange管理センター > メールフロー > ルール > ルールの追加
2. ルール名: `セキュアダウンロード転送`
3. 条件:
   - 送信者が組織内のユーザー
   - 受信者が組織外のユーザー
   - メッセージに添付ファイルが含まれている
4. アクション:
   - メッセージのコピーをリダイレクト → `ppap-processor@example.com`

### Step 4: アプリケーションデプロイ

```bash
# App Service にデプロイ
az webapp up \
    --resource-group rg-secure-download \
    --name sd-webapp \
    --runtime "PYTHON:3.12"

# データベースマイグレーション
az webapp ssh --resource-group rg-secure-download --name sd-webapp
# SSH内で:
# alembic -c migrations/alembic.ini upgrade head

# Azure Functions デプロイ
cd functions
func azure functionapp publish sd-functions
```

### Step 5: Graph API Webhook サブスクリプション作成

Azure Functions デプロイ後、サブスクリプション管理エンドポイントを呼び出して Graph API の Change Notifications サブスクリプションを作成します。

```bash
# Functions のHTTPエンドポイントを呼び出してサブスクリプションを作成
curl -X POST https://sd-functions.azurewebsites.net/api/create-subscription \
    -H "x-functions-key: YOUR_FUNCTION_KEY"
```

### Step 6: カスタムドメイン + SSL

1. Azure Front Door にカスタムドメイン `download.example.com` を追加
2. DNS に CNAME レコードを設定
3. Azure Front Door のマネージド証明書を有効化

---

## ローカル開発環境

### セットアップ

```bash
# リポジトリクローン
git clone https://github.com/masaspc/AzurePPAP.git
cd AzurePPAP

# Python仮想環境
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 環境変数（開発用）
cp .env.example .env
# .env を編集
```

### ローカルDB

```bash
# PostgreSQLにDBとユーザーを作成
sudo -u postgres createuser app_user
sudo -u postgres createdb -O app_user secure_download

# マイグレーション実行
alembic -c migrations/alembic.ini upgrade head
```

### 開発サーバー起動

```bash
# FastAPI開発サーバー
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Azure Functions ローカル起動
cd functions
func start
```

### テスト実行

```bash
pytest
pytest --cov=app --cov-report=html
```

---

## API リファレンス

### ダウンロードポータル（受信者向け）

| メソッド | パス | 説明 |
|---------|------|------|
| `GET` | `/d/{download_token}` | ダウンロードページ表示 |
| `POST` | `/d/{download_token}/request-code` | 認証コードリクエスト |
| `POST` | `/d/{download_token}/verify` | 認証コード検証 |
| `GET` | `/d/{download_token}/download/{attachment_id}` | ファイルダウンロード |

### 送信者向け（Entra ID認証必須）

| メソッド | パス | 説明 |
|---------|------|------|
| `GET` | `/sender/` | 送信履歴一覧 |
| `GET` | `/sender/transfer/{id}` | 送信詳細（DL状況） |
| `POST` | `/sender/transfer/{id}/revoke` | URL無効化 |

### 管理者向け（Entra ID + 管理者グループ必須）

| メソッド | パス | 説明 |
|---------|------|------|
| `GET` | `/admin/` | ダッシュボード |
| `GET` | `/admin/settings` | システム設定画面 |
| `PUT` | `/admin/settings` | システム設定変更 |
| `GET` | `/admin/excluded-domains` | 除外ドメイン管理 |
| `POST` | `/admin/excluded-domains` | 除外ドメイン追加 |
| `DELETE` | `/admin/excluded-domains/{id}` | 除外ドメイン削除 |
| `GET` | `/admin/audit-logs` | 監査ログ閲覧 |
| `GET` | `/admin/audit-logs/export` | 監査ログCSV出力 |

### 内部API

| メソッド | パス | 説明 |
|---------|------|------|
| `GET` | `/internal/health` | ヘルスチェック |

---

## 運用手順

### アプリケーション更新

Azure App Service + GitHub Actions によるCI/CDを推奨:

```yaml
# .github/workflows/deploy.yml で自動デプロイ
# main ブランチへのpush → App Service に自動デプロイ
```

手動デプロイの場合:

```bash
az webapp up --resource-group rg-secure-download --name sd-webapp
```

### データベースバックアップ

Azure Database for PostgreSQL Flexible Server の自動バックアップ機能を使用:
- 自動バックアップ: 毎日（保持期間7〜35日、デフォルト7日）
- ポイントインタイムリストア対応

### スケーリング

```bash
# App Service スケールアップ
az appservice plan update \
    --name sd-plan \
    --resource-group rg-secure-download \
    --sku B2

# App Service スケールアウト
az monitor autoscale create \
    --resource-group rg-secure-download \
    --name sd-autoscale \
    --min-count 1 --max-count 3 --count 1
```

---

## データベース設計

VPS版と同一のスキーマを使用:

```
transfers --+-- recipients (1:N)
            +-- attachments (1:N) -- download_logs (1:N)
            +-- auth_codes (1:N)
            +-- auth_sessions (1:N)

system_settings (独立)
excluded_domains (独立)
audit_logs (独立)
```

---

## セキュリティ

| 対策 | 実装 |
|------|------|
| ファイル暗号化 | AES-256 (Fernet) で保管時暗号化 + Blob Storage SSE |
| 通信暗号化 | HTTPS必須 (TLS 1.2+, Azure Front Door マネージド証明書) |
| 認証コード | 6桁ワンタイム、10分有効、5回失敗でロック |
| URL推測防止 | UUID v4 ベース（122ビットランダム） |
| WAF | Azure WAF (OWASP Core Rule Set + カスタムルール) |
| ネットワーク | VNet統合 + Private Endpoint (DB, Storage, Key Vault) |
| シークレット管理 | Azure Key Vault + Managed Identity |
| セッション管理 | HttpOnly + Secure Cookie, DB保存 |
| 監査ログ | 全管理操作を記録、CSV出力可能 |
| HTTPヘッダー | HSTS, X-Content-Type-Options, X-Frame-Options, CSP |
| Entra ID | Managed Identity によるサービス間認証 |

---

## コスト

### 月額ランニングコスト（試算）

| 項目 | SKU / プラン | 月額（税抜概算） |
|------|-------------|----------------|
| App Service | B1 (1 vCPU, 1.75 GB) | 約1,750円 |
| Azure Database for PostgreSQL | Burstable B1ms (1 vCPU, 2 GB) | 約2,500円 |
| Azure Blob Storage | LRS, ~10GB | 約30円 |
| Azure Functions | Consumption Plan | 約0円（無料枠内） |
| Azure Key Vault | Standard | 約50円 |
| Azure Front Door | Standard | 約4,500円 |
| Application Insights | ~5GB/月 | 約0円（無料枠5GB） |
| **合計** | | **約8,830円/月** |

### 年間コスト比較

| 構成 | 年間コスト |
|------|-----------|
| HENNGE One DLP | 約412,800円 |
| ConoHa VPS版（冗長構成） | 約33,876円 |
| **Azure版** | **約105,960円** |

> Azure版はVPS版よりコストは高くなりますが、インフラ管理が不要で Entra ID との統合がシームレスであるメリットがあります。
> Front Door を Azure Application Gateway に変更するとコストを下げられます（約2,000円/月）。
> また、App Service の Free/Shared プランや PostgreSQL の開発用SKUを使えば検証環境のコストを抑えられます。

---

## ライセンス

Proprietary
