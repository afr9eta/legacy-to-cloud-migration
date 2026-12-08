# Azure storage scaffold

This configuration is a starting point, not a production network design. It creates billable Azure resources. Public blob access is disabled, but the storage endpoint remains reachable over the public network; restrict network access and use private endpoints for production. No credentials are committed.

With Terraform and Azure CLI installed, authenticate using `az login`, select your subscription, and export `ARM_SUBSCRIPTION_ID` with its ID. Use a globally unique storage name:

```bash
terraform init
terraform validate
terraform plan -var='storage_account_name=youruniquelabname'
```

Review the plan and costs before choosing to apply it. Remove disposable resources when finished. The provider and plan have not been validated in this project environment.
