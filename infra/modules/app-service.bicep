// Azure App Service (Linux, Python 3.12)

@description('App Service Plan 名')
param appServicePlanName string

@description('Web App 名')
param webAppName string

@description('デプロイリージョン')
param location string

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

resource appServicePlan 'Microsoft.Web/serverfarms@2023-01-01' = {
  name: appServicePlanName
  location: location
  kind: 'linux'
  sku: {
    name: 'B1'
    tier: 'Basic'
  }
  properties: {
    reserved: true // Linux
  }
}

resource webApp 'Microsoft.Web/sites@2023-01-01' = {
  name: webAppName
  location: location
  properties: {
    serverFarmId: appServicePlan.id
    httpsOnly: true
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.12'
      appCommandLine: 'gunicorn app.main:app -w 4 -k uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000'
      alwaysOn: true
      ftpsState: 'Disabled'
      minTlsVersion: '1.2'
      appSettings: [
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
          name: 'SCM_DO_BUILD_DURING_DEPLOYMENT'
          value: 'true'
        }
        {
          name: 'WEBSITES_PORT'
          value: '8000'
        }
      ]
    }
  }
}

output defaultHostName string = webApp.properties.defaultHostName
output webAppName string = webApp.name
