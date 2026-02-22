// Azure Functions (Python v2, Consumption Plan)

@description('Function App 名')
param functionAppName string

@description('デプロイリージョン')
param location string

@description('既存の Storage Account 名')
param storageAccountName string

@description('PostgreSQL 接続文字列')
@secure()
param databaseUrl string

@description('Azure Storage 接続文字列')
@secure()
param storageConnectionString string

@description('Application Insights 接続文字列')
param appInsightsConnectionString string

@description('ポータルドメイン')
param portalDomain string

resource functionsPlan 'Microsoft.Web/serverfarms@2023-01-01' = {
  name: '${functionAppName}-plan'
  location: location
  kind: 'linux'
  sku: {
    name: 'Y1'
    tier: 'Dynamic'
  }
  properties: {
    reserved: true
  }
}

resource existingStorage 'Microsoft.Storage/storageAccounts@2023-01-01' existing = {
  name: storageAccountName
}

resource functionApp 'Microsoft.Web/sites@2023-01-01' = {
  name: functionAppName
  location: location
  kind: 'functionapp,linux'
  properties: {
    serverFarmId: functionsPlan.id
    httpsOnly: true
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.12'
      ftpsState: 'Disabled'
      minTlsVersion: '1.2'
      appSettings: [
        {
          name: 'AzureWebJobsStorage'
          value: 'DefaultEndpointsProtocol=https;AccountName=${existingStorage.name};AccountKey=${existingStorage.listKeys().keys[0].value};EndpointSuffix=core.windows.net'
        }
        {
          name: 'FUNCTIONS_EXTENSION_VERSION'
          value: '~4'
        }
        {
          name: 'FUNCTIONS_WORKER_RUNTIME'
          value: 'python'
        }
        {
          name: 'DATABASE_URL'
          value: databaseUrl
        }
        {
          name: 'AZURE_STORAGE_CONNECTION_STRING'
          value: storageConnectionString
        }
        {
          name: 'AZURE_STORAGE_CONTAINER_NAME'
          value: 'secure-files'
        }
        {
          name: 'PORTAL_DOMAIN'
          value: portalDomain
        }
        {
          name: 'APPLICATIONINSIGHTS_CONNECTION_STRING'
          value: appInsightsConnectionString
        }
        {
          name: 'GRAPH_WEBHOOK_URL'
          value: 'https://${functionAppName}.azurewebsites.net/api/graph-webhook'
        }
      ]
    }
  }
}

output defaultHostName string = functionApp.properties.defaultHostName
output functionAppName string = functionApp.name
