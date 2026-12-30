# Azure data landing zone: guide and first apply

Plain-language guide to the Terraform module in `terraform/modules/data-landing-zone-azure` and the root config in
`terraform/envs/azure-dlz`. This module has never been applied to a real Azure account. CI runs offline Terraform
and policy checks only; the first-apply steps below are for running locally against your own subscription.

---

## What this is

This repo ships a **data landing zone for one team or project**, not an **enterprise landing zone**.
You get a small, repeatable Azure home for data: a lake, a secret store, a keyless identity, and a Databricks
workspace pointed at the lake.
An **enterprise** landing zone adds subscription vending, management groups, Azure Policy guardrails, hub-and-spoke
networking, and central logging. This module deliberately does not build those patterns.

---

## The parts

An **Azure subscription** is your billing and permission boundary, similar to one **GCP project** or one **AWS
account** used for a team. Everything in the table below lives inside that subscription.

**Terms used once:** **ADLS Gen2** is Azure's analytics data lake on blob storage (not a separate product you buy
alone). **HNS** (hierarchical namespace) adds folders on top of blobs, like prefix directories in GCS or S3.
**LRS** (locally redundant storage) stores three copies in one Azure region, the simplest replication tier; check
current pricing. **ARM** (Azure Resource Manager) is the control-plane API Terraform calls to create and update
resources; it is not CPU architecture. **SystemAssigned** means Azure creates a managed identity on that resource
and deletes it with the resource (unlike a user-assigned identity you reuse).

| Part | Azure resource | What it does | GCP twin | AWS twin |
|------|----------------|--------------|----------|----------|
| Group | `azurerm_resource_group` `rg-<prefix>-<env>-dlz` | Groups every resource for this stack. Terraform passes the same `tags` map onto each resource; Azure does **not** copy resource-group tags onto children by itself. | No resource-group twin: resources live in the **project**; **labels** play the tagging role | No single RG; you tag each resource |
| Lake | `azurerm_storage_account` (StorageV2, HNS on) + `azurerm_storage_container` per name in `containers` | ADLS Gen2 lake; default containers `bronze`, `silver`, `gold` | Cloud Storage **buckets**, one per container (HNS paths ≈ prefixes) | S3 **buckets**, one per container |
| Secrets | `azurerm_key_vault` (standard, RBAC only) | Empty vault for team secrets; Terraform never stores secret **values** | Secret Manager | Secrets Manager |
| Workload identity | `azurerm_user_assigned_identity` `id-<prefix>-<env>-dlz` | Stable identity for apps (orchestrators, ETL jobs, scripts) with data-plane roles on lake and vault | Service account + IAM | IAM role you attach to a compute profile |
| Databricks workspace | `azurerm_databricks_workspace` `dbx-<prefix>-<env>-dlz` (Premium, `no_public_ip = true`) | Managed Databricks workspace shell; **no cluster** in this module | **Databricks on GCP** (Dataproc is a different product) | **Databricks on AWS** (EMR is a different product) |
| Databricks connector | `azurerm_databricks_access_connector` `ac-<prefix>-<env>-dlz` (SystemAssigned) | Identity Databricks uses to reach the lake without account keys | Databricks **service account** + bucket IAM | IAM role for Databricks on S3 |

When `enable_databricks = false`, the workspace, connector, and their outputs are omitted (`null`).

---

## How access works without keys

**Entra ID** (formerly Azure AD) is Microsoft's identity directory. Humans sign in with `az login`; apps use
**managed identities** (Azure creates and rotates credentials for you).

This module uses two identities:

1. **User-assigned identity** (`id-...-dlz`): for your workloads. It gets **Storage Blob Data Contributor** on the
   storage account (read and write blobs) and **Key Vault Secrets User** on the vault (read secrets only). These are
   **RBAC data-plane** roles: they touch data, not ARM control-plane settings.
2. **Databricks access connector** (SystemAssigned): for Databricks to read and write the lake; the connector's
   identity gets **Storage Blob Data Contributor** on the storage account.

The storage account has **`shared_access_key_enabled = false`**, so there is no storage account key to leak. Clients
must use Entra ID (OAuth), which is what managed identities use under the hood.

Admins you list in `admin_object_ids` get **Key Vault Secrets Officer** (create and update secrets) and **Storage Blob
Data Owner** so you can bootstrap the vault and lake without subscription-wide roles.

```mermaid
flowchart LR
  subgraph humans["Humans"]
    U[You via az login]
  end
  subgraph ids["Managed identities"]
    UAI[id-prefix-env-dlz]
    AC[Databricks access connector]
  end
  subgraph rbac["RBAC data-plane roles"]
    R1[Storage Blob Data Contributor]
    R2[Key Vault Secrets User]
  end
  subgraph data["Data plane"]
    LA[(ADLS Gen2 lake)]
    KV[(Key Vault)]
  end
  U -->|admin_object_ids| KV
  U -->|admin_object_ids| LA
  UAI --> R1 --> LA
  UAI --> R2 --> KV
  AC --> R1 --> LA
  DBX[Databricks workspace] -.-> AC
```

---

## How other projects use it

**Inputs** (set in `terraform.tfvars`, never committed): `subscription_id`, `name_prefix`, `environment`,
`location`, optional `admin_object_ids`, `containers`, `enable_databricks`, tags.

**Outputs** (one call per environment after apply): `resource_group_name`, `storage_account_name`, `dfs_endpoint`,
`container_urls`, `key_vault_uri`, `identity_client_id` / `identity_principal_id`, and when Databricks is on,
`databricks_workspace_url`, `databricks_workspace_id`, `access_connector_id`.

**Examples:**

- **Orchestrator workload**: read `container_urls` and use the user-assigned identity's client id (on a VM or in a
  container workload) to list or copy blobs in `bronze`, `silver`, or `gold` without keys.
- **Ingestion or API job**: store API tokens in Key Vault; the same identity reads them at runtime.
- **MLflow**: point artifact storage at a container URL from `container_urls`; identity-backed access only.
- **Per environment**: run Terraform once per `environment` (`dev`, `test`, `prod`) with the same module code so
  dev and prod stay structurally identical; only names, tags, and `key_vault_purge_protection` differ.

This module does **not** wire an orchestrator, ETL job, or MLflow for you. It only creates the shared landing zone
they consume.

---

## What is tested and what is not

**Tested in CI and locally (no Azure account):**

- `pytest` structural checks (`tests/`), `terraform fmt`, `init -backend=false`, `validate`, `tflint`,
  **`terraform test`** with **`mock_provider "azurerm"`** (see `terraform/modules/data-landing-zone-azure/tests/`),
  and Conftest policy checks. Tests use mocked providers with no Azure credentials, so they never call the real cloud.

**Not tested here (out of scope):**

- Unity Catalog metastore, storage credential, and external locations (need the `databricks` provider at account level).
- Private endpoints and VNet injection for the workspace or storage.
- Diagnostic settings to Log Analytics.
- CI login to Azure with OIDC.
- A real `terraform apply` on your subscription (see the first-apply steps below).

---

## Policy checks

**What they are.** Rego policies under `policy/azure/` run offline with [Conftest](https://www.conftest.dev/)
against the module's `.tf` source (not `terraform plan` output). They encode the module's security rules: no storage
shared keys, HNS lake, TLS and public-access settings, RBAC Key Vault without legacy access policies, no
`azurerm_key_vault_secret` resources, no subscription-wide role assignments, Premium Databricks, and required `tags`
on taggable resources.

| ID | Protects |
|----|----------|
| DLZ-001 | Storage accounts must not enable shared access keys (Entra-only). |
| DLZ-002 | Lake storage must use hierarchical namespace (ADLS Gen2). |
| DLZ-003 | Minimum TLS 1.2 and no nested public blob access. |
| DLZ-004 | Key Vault uses RBAC, not `access_policy` blocks. |
| DLZ-005 | Terraform never declares secret values in state. |
| DLZ-006 | Role assignments stay on resource scopes, not whole subscriptions or management groups. |
| DLZ-007 | Databricks workspace SKU is Premium (Unity Catalog path). |
| DLZ-008 | Taggable resources declare `tags` (values may be `local.tags`; policies only see source). |

**How to run.** Use local Conftest on `PATH`, or the pinned image in `versions.yaml`:

```powershell
conftest test --parser hcl2 -p policy/azure terraform/modules/data-landing-zone-azure/*.tf
conftest verify -p policy/azure
```

With Docker:

```powershell
docker run --rm -v "${PWD}:/project" -w /project openpolicyagent/conftest:v0.71.1 `
  test --parser hcl2 -p policy/azure terraform/modules/data-landing-zone-azure/*.tf
docker run --rm -v "${PWD}:/project" -w /project openpolicyagent/conftest:v0.71.1 `
  verify -p policy/azure
```

CI runs the same checks. Policies read static HCL; they cannot see values only computed at apply time (for example
the random suffix on vault names).

---

## First real apply

**Prerequisites**

1. An Azure **free account** or **pay-as-you-go subscription** you control. Databricks' 14-day trial and any
   workspace clusters need a **pay-as-you-go** subscription; a free-trial-only subscription is not enough for
   Databricks.
2. **Budget alert first, before any apply.** Set a small monthly cap with email notifications at 50% and 100%:
   - Open the Azure portal and go to **Cost Management + Billing** -> **Budgets**.
   - Select your subscription scope and click **Add**.
   - Name the budget, choose a monthly reset period, and set a small amount (for example €5).
   - Under alerts, add two actual-cost thresholds: **50%** and **100%**, with your email address as the recipient.
   - Save the budget before running `terraform apply`.
3. **Azure CLI**: install, then run `az login`. Confirm the active subscription with `az account show` (never commit
   a real subscription id to this repo).
4. Copy `terraform/envs/azure-dlz/terraform.tfvars.example` to `terraform.tfvars` in the same folder. Set
   `subscription_id`, `name_prefix`, `environment`, `location`, and your Entra **object id** in `admin_object_ids`
   so you can manage the vault and lake after apply. Read the signed-in user's object id with:

   ```powershell
   az ad signed-in-user show --query id -o tsv
   ```

   The example defaults `location` to `germanywestcentral`. **Databricks in that region was not checked on a live
   subscription** in this repo. If apply fails because the workspace SKU is not offered there, set `location` to
   `westeurope`. Never commit `terraform.tfvars`.
5. **State:** `terraform/envs/azure-dlz` uses local state by default. If you want remote state (for example in an
   Azure Storage account), add a hand-written `backend.tf` in `terraform/envs/azure-dlz/`; `.gitignore` ignores it.

**Commands** (from repo root; PowerShell 7):

```powershell
cd terraform/envs/azure-dlz
terraform init
terraform plan -out tfplan
terraform apply tfplan
```

Review the plan: you should see the resource group, storage account and containers, Key Vault, user-assigned identity,
role assignments, and (by default) the Databricks workspace and access connector.

**What may cost money**

- Storage account with LRS and any stored data (check current pricing).
- Key Vault operations and soft-deleted vault retention (check current pricing).
- Databricks **workspace** resource (Premium SKU) while it exists, even with **no cluster running** (check current
  pricing for your region). Do **not** create or start a cluster on the first visit.
- Data egress and any future compute you add later (check current pricing). They are not created by this module's
  first run.

**After apply:** note outputs with `terraform output`. Open the Databricks URL only to confirm the workspace exists;
do not start a cluster.

**Teardown**

```powershell
cd terraform/envs/azure-dlz
terraform destroy
```

**Check nothing important is left:**

1. In the portal, confirm resource group `rg-<prefix>-<env>-dlz` is **gone**.
2. Confirm managed resource group `rg-<prefix>-<env>-dbx-mrg` is **gone** (Databricks creates it for workspace
   resources).
3. Key Vault is **soft-deleted** for seven days by default. In Key Vault -> **Manage deleted vaults**, you can
   optionally purge the soft-deleted vault if you need the name free immediately (the vault name includes a
   random suffix; purge protection must stay off in dev, as in the example tfvars).

If destroy fails on a role assignment, wait a minute and retry; Entra propagation can lag.
