terraform {
  required_version = ">= 1.6"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.14"
    }
  }

  # Remote state (recommended). State contains the PostgreSQL admin password read from Key Vault,
  # so keep it in an encrypted, access-controlled storage account.
  # backend "azurerm" {
  #   resource_group_name  = "rg-boardguard-tfstate"
  #   storage_account_name = "stboardguardtfstate"
  #   container_name       = "tfstate"
  #   key                  = "boardguard.prod.tfstate"
  #   use_azuread_auth     = true
  # }
}

provider "azurerm" {
  features {}
  subscription_id = var.subscription_id
}
