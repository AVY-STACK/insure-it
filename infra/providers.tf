# Everything is in ap-south-1. The single exception is the CloudFront ACM certificate, which AWS requires in
# us-east-1. The alias is used for that one resource and nothing else.
provider "aws" {
  region = "ap-south-1"

  default_tags {
    tags = local.tags
  }
}

provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1" # CloudFront certificate only

  default_tags {
    tags = local.tags
  }
}
