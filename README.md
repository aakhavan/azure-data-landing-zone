# azure-data-landing-zone

A small, repeatable Azure data landing zone for one team or project, written in Terraform with offline mock tests and
Conftest policy checks.

> **Status:** This module has never been applied to a real Azure account. It has been checked offline only, using
> Terraform validation, mock-provider tests, Conftest Rego policies, and Python structural checks.

## What it creates

Module: `terraform/modules/data-landing-zone-azure`. Root environment: `terraform/envs/azure-dlz`.

- **Resource group** (`rg-<prefix>-<env>-dlz`) holding all resources in the stack.
- **ADLS Gen2 data lake** (`azurerm_storage_account` with hierarchical namespace enabled) and default containers
  `bronze`, `silver`, and `gold`.
- **Key Vault** (`azurerm_key_vault`, standard SKU) for team secrets, created empty.
- **User-assigned managed identity** (`id-<prefix>-<env>-dlz`) with data-plane roles on the lake and vault.
- **Optional Databricks workspace** (`dbx-<prefix>-<env>-dlz`, Premium SKU) and **access connector**
  (`ac-<prefix>-<env>-dlz`, SystemAssigned identity) with lake access, controlled by `enable_databricks`.

## How it is secured

- **No storage account keys:** `shared_access_key_enabled = false`, so every client authenticates with Entra ID.
- **TLS and public access:** minimum TLS 1.2 and `allow_nested_items_to_be_public = false`.
- **RBAC-only Key Vault:** `rbac_authorization_enabled = true`, no legacy `access_policy` blocks, and no
  `azurerm_key_vault_secret` values in Terraform state.
- **Resource-scoped RBAC:** workload identity receives *Storage Blob Data Contributor* and *Key Vault Secrets User*;
  the Databricks connector receives *Storage Blob Data Contributor*; optional `admin_object_ids` receive
  *Storage Blob Data Owner* and *Key Vault Secrets Officer*. No subscription-wide role assignments.
- **Databricks:** Premium SKU with `no_public_ip = true`.

## Try it offline

No Azure account or credentials are needed for the offline checks. Tool and provider pins live in `versions.yaml`.

```powershell
# Python structural checks (requires uv and Python 3.12)
uv run pytest -q

# Terraform formatting, validation, and mock-provider tests (requires Terraform ~> 1.13.0)
terraform -chdir=terraform fmt -check -recursive
terraform -chdir=terraform/envs/azure-dlz init -backend=false -input=false
terraform -chdir=terraform/envs/azure-dlz validate
terraform -chdir=terraform/modules/data-landing-zone-azure init -backend=false -input=false
terraform -chdir=terraform/modules/data-landing-zone-azure test
```

## Policy checks

Rego policies under `policy/azure/` check the module's `.tf` files directly for eight security rules (`DLZ-001`
through `DLZ-008`), with negative fixtures under `policy/azure/fixtures/`. Run them with Docker and the pinned
Conftest image from `versions.yaml` (or with local `conftest` on `PATH`):

```powershell
docker run --rm -v "${PWD}:/project" -w /project openpolicyagent/conftest:v0.71.1 `
  test --parser hcl2 -p policy/azure terraform/modules/data-landing-zone-azure/*.tf
docker run --rm -v "${PWD}:/project" -w /project openpolicyagent/conftest:v0.71.1 `
  verify -p policy/azure
```

`.github/workflows/ci.yml` runs `pytest`, `terraform fmt`, `validate`, `tflint`, mock-provider `terraform test`,
and both Conftest commands on every push and pull request, with no secrets.

## Limits

- Single-team data landing zone, not an enterprise landing zone (no management groups, subscription vending, hub
  VNet, or Azure Policy sets).
- No Unity Catalog metastore, storage credential, or external locations.
- No private endpoints, VNet injection, diagnostic settings, or CI OIDC login to Azure.
- Uses local Terraform state by default; add a hand-written `backend.tf` (git-ignored) if you want remote state.
- For the full walkthrough, architecture diagram, cost notes, and first-apply steps, see [docs/guide.md](docs/guide.md).

## License

[MIT](LICENSE).
