"""Offline checks of the Azure data landing zone Terraform sources. No terraform binary needed."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
TF = ROOT / "terraform"
AZURE_DLZ = TF / "modules" / "data-landing-zone-azure"


def _strip_comments(text: str) -> str:
    return "\n".join(re.sub(r"(#|//).*$", "", line) for line in text.splitlines())


def test_azure_dlz_versions_recorded():
    versions = yaml.safe_load((ROOT / "versions.yaml").read_text(encoding="utf-8"))["terraform"]
    constraint = versions["providers"]["hashicorp/azurerm"]["constraint"]
    for f in (AZURE_DLZ / "versions.tf", TF / "envs" / "azure-dlz" / "main.tf"):
        text = f.read_text(encoding="utf-8")
        assert f'required_version = "{versions["required_version"]}"' in text, f.name
        assert re.search(rf'version\s*=\s*"{re.escape(constraint)}"', text), f.name


def test_azure_dlz_storage_locked_down():
    main = (AZURE_DLZ / "main.tf").read_text(encoding="utf-8")
    assert "is_hns_enabled                  = true" in main or re.search(r"is_hns_enabled\s*=\s*true", main)
    assert re.search(r"shared_access_key_enabled\s*=\s*false", main)
    assert re.search(r"allow_nested_items_to_be_public\s*=\s*false", main)
    assert re.search(r'min_tls_version\s*=\s*"TLS1_2"', main)


def test_azure_dlz_key_vault_rbac_only():
    main = (AZURE_DLZ / "main.tf").read_text(encoding="utf-8")
    assert "azurerm_key_vault" in main
    assert re.search(r"rbac_authorization_enabled\s*=\s*true", main) or re.search(
        r"enable_rbac_authorization\s*=\s*true", main
    )
    assert "access_policy" not in main
    assert "azurerm_key_vault_secret" not in main


def test_azure_dlz_env_shape():
    env = TF / "envs" / "azure-dlz"
    assert {f.name for f in env.glob("*.tf")} == {"main.tf", "variables.tf", "outputs.tf"}
    assert (env / "terraform.tfvars.example").is_file()
    main = (env / "main.tf").read_text(encoding="utf-8")
    assert 'source = "../../modules/data-landing-zone-azure"' in main
    assert not re.search(r"\bbackend\s+\"", _strip_comments(main))


def test_azure_dlz_databricks_premium_and_connector():
    main = (AZURE_DLZ / "main.tf").read_text(encoding="utf-8")
    out = (AZURE_DLZ / "outputs.tf").read_text(encoding="utf-8")
    env_out = (TF / "envs" / "azure-dlz" / "outputs.tf").read_text(encoding="utf-8")
    assert "azurerm_databricks_workspace" in main
    assert re.search(r'sku\s*=\s*"premium"', main)
    assert "azurerm_databricks_access_connector" in main
    assert re.search(r'type\s*=\s*"SystemAssigned"', main)
    assert re.search(r"no_public_ip\s*=\s*true", main)
    assert "managed_resource_group_name" in main
    assert main.count("Storage Blob Data Contributor") >= 2
    for name in ("databricks_workspace_url", "databricks_workspace_id", "access_connector_id"):
        assert f'output "{name}"' in out
        assert f'output "{name}"' in env_out
    assert any((AZURE_DLZ / "tests").glob("databricks.tftest.hcl")) or "enable_databricks" in (
        AZURE_DLZ / "tests" / "main.tftest.hcl"
    ).read_text(encoding="utf-8")


def test_azure_dlz_databricks_optional():
    main = (AZURE_DLZ / "main.tf").read_text(encoding="utf-8")
    out = (AZURE_DLZ / "outputs.tf").read_text(encoding="utf-8")
    one_line = out.replace("\n", " ")
    assert re.search(r'resource\s+"azurerm_databricks_workspace"', main)
    assert re.search(r'resource\s+"azurerm_databricks_access_connector"', main)
    assert re.search(r'resource\s+"azurerm_role_assignment"\s+"databricks_connector_storage"', main)
    assert len(re.findall(r"count\s*=\s*var\.enable_databricks", main)) >= 3
    assert "var.enable_databricks ? one(azurerm_databricks_workspace.dlz[*]" in one_line
    assert "var.enable_databricks ? one(azurerm_databricks_access_connector.lake[*]" in one_line
