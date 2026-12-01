variable "subscription_id" {
  type        = string
  description = "Azure subscription to deploy into."
}

variable "project" {
  type    = string
  default = "boardguard"
}

variable "environment" {
  type    = string
  default = "prod"
  validation {
    condition     = contains(["dev", "test", "prod"], var.environment)
    error_message = "environment must be dev, test or prod."
  }
}

variable "location" {
  type    = string
  default = "westeurope"
}

variable "api_image" {
  type        = string
  description = "Fully qualified API image, e.g. ghcr.io/<owner>/boardguard-api:<tag>."
}

variable "web_image" {
  type        = string
  description = "Fully qualified web image, e.g. ghcr.io/<owner>/boardguard-web:<tag>."
}

variable "key_vault_id" {
  type        = string
  description = "Resource ID of an existing Key Vault (RBAC mode) that holds the secrets below."
}

variable "postgres_admin_password_secret_name" {
  type        = string
  default     = "boardguard-pg-admin-password"
  description = "Key Vault secret with the PostgreSQL administrator password."
}

variable "database_url_secret_name" {
  type        = string
  default     = "boardguard-database-url"
  description = "Key Vault secret holding BG_DATABASE_URL (postgresql://user:password@host:5432/db?sslmode=require)."
}

variable "postgres_admin_login" {
  type    = string
  default = "bgadmin"
}

variable "postgres_sku" {
  type    = string
  default = "GP_Standard_D2ds_v5"
}

variable "postgres_storage_mb" {
  type    = number
  default = 65536
}

variable "vnet_cidr" {
  type    = string
  default = "10.40.0.0/16"
}

variable "cors_origins" {
  type        = list(string)
  default     = []
  description = "Extra allowed browser origins for the API (the web app's own FQDN is added automatically)."
}

variable "nginx_resolver" {
  type        = string
  default     = "168.63.129.16"
  description = "DNS resolver nginx uses to find the internal API FQDN (Azure-provided DNS by default)."
}

variable "llm_base_url" {
  type        = string
  default     = ""
  description = "Optional OpenAI-compatible endpoint, e.g. https://<resource>.openai.azure.com/openai/v1/. Empty keeps the local engine."
}

variable "llm_model" {
  type        = string
  default     = "gpt-4o-mini"
  description = "Model or deployment name used when llm_base_url is set."
}

variable "llm_api_key_secret_name" {
  type        = string
  default     = ""
  description = "Key Vault secret holding the LLM API key. Empty keeps the local engine."
}

variable "tags" {
  type    = map(string)
  default = {}
}
