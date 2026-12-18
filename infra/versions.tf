terraform {
  required_version = ">= 1.6.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  # Remote state in S3 (ap-south-1) with a DynamoDB lock table, both created once by infra/bootstrap.
  # Values come from backend.hcl:  terraform init -backend-config=backend.hcl
  backend "s3" {}
}
