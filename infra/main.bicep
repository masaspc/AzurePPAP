// Secure Download for Azure - メインデプロイテンプレート
// 使用方法:
//   az deployment group create \
//     --resource-group rg-secure-download \
//     --template-file infra/main.bicep \
//     --parameters portalDomain=download.example.com administratorLogin=sdadmin administratorPassword='SECURE_PASSWORD'

@description('アプリケーションのカスタムドメイン')
param portalDomain string

@description('PostgreSQL 管理者ユーザー名')
param administratorLogin string

@secure()
@description('PostgreSQL 管理者パスワード')
param administratorPassword string

@description('デプロイリージョン')
param location string = resourceGroup().location

@description('環境名（dev/staging/prod）')
@allowed(['dev', 'staging', 'prod'])
param environment string = 'prod'

// リソース名の接頭辞
var prefix = 'sd-${environment}'
var uniqueSuffix = uniqueString(resourceGroup().id)

// ---------------------------------------------------------------------------
// Azure Database for PostgreSQL Flexible Server
// ---------------------------------------------------------------------------
module postgresql 'modules/postgresql.bicep' = {
  name: 'postgresql'
  params: {
    serverName: '${prefix}-pg-${uniqueSuffix}'
    location: location
    administratorLogin: administratorLogin
    administratorPassword: administratorPassword
    databaseName: 'secure_download'
  }
}

// ---------------------------------------------------------------------------
// Azure Storage Account (Blob Storage)
// ---------------------------------------------------------------------------
module storage 'modules/storage.bicep' = {
  name: 'storage'
  params: {
    storageAccountName: 'sd${uniqueSuffix}'
    location: location
    containerName: 'secure-files'
  }
}

// ---------------------------------------------------------------------------
// Azure Key Vault
// ---------------------------------------------------------------------------
module keyvault 'modules/keyvault.bicep' = {
  name: 'keyvault'
  params: {
    keyVaultName: '${prefix}-kv-${uniqueSuffix}'
    location: location
  }
}

// ---------------------------------------------------------------------------
// Application Insights
// ---------------------------------------------------------------------------
resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2022-10-01' = {
  name: '${prefix}-logs'
  location: location
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: '${prefix}-insights'
  location: location
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logAnalytics.id
  }
}

// ---------------------------------------------------------------------------
// Azure App Service (FastAPI Web アプリ)
// ---------------------------------------------------------------------------
module appService 'modules/app-service.bicep' = {
  name: 'appService'
  params: {
    appServicePlanName: '${prefix}-plan'
    webAppName: '${prefix}-webapp-${uniqueSuffix}'
    location: location
    databaseUrl: postgresql.outputs.connectionString
    storageConnectionString: storage.outputs.connectionString
    appInsightsConnectionString: appInsights.properties.ConnectionString
    portalDomain: portalDomain
  }
}

// ---------------------------------------------------------------------------
// Azure Functions (メール処理 + 定期タスク)
// ---------------------------------------------------------------------------
module functions 'modules/functions.bicep' = {
  name: 'functions'
  params: {
    functionAppName: '${prefix}-func-${uniqueSuffix}'
    location: location
    storageAccountName: storage.outputs.storageAccountName
    databaseUrl: postgresql.outputs.connectionString
    storageConnectionString: storage.outputs.connectionString
    appInsightsConnectionString: appInsights.properties.ConnectionString
    portalDomain: portalDomain
  }
}

// ---------------------------------------------------------------------------
// Outputs
// ---------------------------------------------------------------------------
output webAppUrl string = appService.outputs.defaultHostName
output functionsUrl string = functions.outputs.defaultHostName
output postgresqlServerName string = postgresql.outputs.serverName
output storageAccountName string = storage.outputs.storageAccountName
output keyVaultName string = keyvault.outputs.keyVaultName
output appInsightsName string = appInsights.name
