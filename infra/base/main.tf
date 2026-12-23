# Everything that is almost free to leave in place: the network, the image store, GitHub's deploy role, the files and
# the user accounts.
# The parts that cost money by the hour are in ../app.
terraform {
  required_version = ">= 1.11"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.75" }
  }
  backend "s3" {
    key          = "base.tfstate"
    use_lockfile = true # two people can't change things at the same time
  }
}

variable "region" {
  description = "Where DevPilot runs. The AWS account allows only its own region, so ../devpilot.sh sets this."
  type        = string
}

provider "aws" {
  region = var.region
  default_tags { tags = { Project = "devpilot" } }
}

# --- Network -----------------------------------------------------------------
# Public subnets: the API, because it has to reach Bedrock. A NAT gateway would hide it, for $33 a month more.
# Private subnets: the database and the sandbox. They have no route to the internet at all.

data "aws_caller_identity" "me" {}

data "aws_availability_zones" "all" {
  state = "available"
}

resource "aws_vpc" "main" {
  cidr_block           = "10.0.0.0/16"
  enable_dns_hostnames = true
  tags                 = { Name = "devpilot" }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
}

resource "aws_subnet" "public" {
  count             = 2
  vpc_id            = aws_vpc.main.id
  cidr_block        = "10.0.${count.index}.0/24"
  availability_zone = data.aws_availability_zones.all.names[count.index]
  tags              = { Name = "devpilot-public-${count.index}" }
}

resource "aws_subnet" "private" {
  count             = 2 # RDS insists on two zones, even for one database
  vpc_id            = aws_vpc.main.id
  cidr_block        = "10.0.${count.index + 10}.0/24"
  availability_zone = data.aws_availability_zones.all.names[count.index]
  tags              = { Name = "devpilot-private-${count.index}" }
  depends_on        = [aws_iam_role_policy.sandbox] # so it's deleted before that role is
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }
}

resource "aws_route_table_association" "public" {
  count          = 2
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# --- Firewalls ---------------------------------------------------------------
# The only path in: API Gateway -> gateway -> api -> database. The sandbox has no rules, so no traffic either way.

resource "aws_security_group" "all" {
  for_each    = toset(["gateway", "api", "database", "sandbox"])
  name        = "devpilot-${each.key}"
  description = "DevPilot ${each.key}"
  vpc_id      = aws_vpc.main.id
  depends_on  = [aws_iam_role_policy.sandbox] # so it's deleted before that role is
}

resource "aws_vpc_security_group_egress_rule" "gateway_to_api" {
  security_group_id            = aws_security_group.all["gateway"].id
  referenced_security_group_id = aws_security_group.all["api"].id
  ip_protocol                  = "tcp"
  from_port                    = 8000
  to_port                      = 8000
}

resource "aws_vpc_security_group_ingress_rule" "api_from_gateway" {
  security_group_id            = aws_security_group.all["api"].id
  referenced_security_group_id = aws_security_group.all["gateway"].id
  ip_protocol                  = "tcp"
  from_port                    = 8000
  to_port                      = 8000
}

resource "aws_vpc_security_group_egress_rule" "api_to_aws" {
  security_group_id = aws_security_group.all["api"].id
  cidr_ipv4         = "0.0.0.0/0" # Bedrock, Lambda and ECR have no fixed addresses
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_security_group_egress_rule" "api_to_database" {
  security_group_id            = aws_security_group.all["api"].id
  referenced_security_group_id = aws_security_group.all["database"].id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

resource "aws_vpc_security_group_ingress_rule" "database_from_api" {
  security_group_id            = aws_security_group.all["database"].id
  referenced_security_group_id = aws_security_group.all["api"].id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

# --- The sandbox's role -------------------------------------------------------
# Here and not in ../app, because Lambda still needs it for some minutes after the function is deleted,
# to clean up its network connection.

resource "aws_iam_role" "sandbox" {
  name = "devpilot-sandbox"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "lambda.amazonaws.com" }
  }] })
}

resource "aws_iam_role_policy" "sandbox" {
  role = aws_iam_role.sandbox.name
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { # Lambda itself needs these to connect the function to our network...
      Effect = "Allow"
      Action = [
        "ec2:AssignPrivateIpAddresses", "ec2:CreateNetworkInterface", "ec2:DeleteNetworkInterface",
        "ec2:DescribeNetworkInterfaces", "ec2:DescribeSubnets", "ec2:UnassignPrivateIpAddresses",
      ]
      Resource = "*"
    },
    { # ...but the code inside the function gets nothing, even if it finds the credentials.
      Effect    = "Deny"
      Action    = "*"
      Resource  = "*"
      Condition = { ArnEquals = { "lambda:SourceFunctionArn" = "arn:aws:lambda:${var.region}:${data.aws_caller_identity.me.account_id}:function:devpilot-sandbox" } }
    },
  ] })
}

# --- Images ------------------------------------------------------------------

resource "aws_ecr_repository" "all" {
  for_each     = toset(["api", "sandbox"])
  name         = "devpilot-${each.key}"
  force_delete = true
  image_scanning_configuration { scan_on_push = true }
}

resource "aws_ecr_lifecycle_policy" "all" {
  for_each   = aws_ecr_repository.all
  repository = each.value.name
  policy = jsonencode({ rules = [{
    rulePriority = 1
    description  = "Keep two images, so storage stays around 10 cents a month"
    selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 2 }
    action       = { type = "expire" }
  }] })
}

resource "aws_ecr_repository_policy" "sandbox" {
  repository = aws_ecr_repository.all["sandbox"].name
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect    = "Allow"
    Principal = { Service = "lambda.amazonaws.com" }
    Action    = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
  }] })
}

# --- GitHub's deploy role ----------------------------------------------------
# GitHub Actions may upload images and restart DevPilot. It can't create anything or change permissions.

# The evals role already trusts only this repository's main branch. Reuse that rule instead of writing it twice.
data "aws_iam_role" "evals" {
  name = "devpilot-evals"
}

resource "aws_iam_role" "deploy" {
  name               = "devpilot-deploy"
  assume_role_policy = data.aws_iam_role.evals.assume_role_policy
}

resource "aws_iam_role_policy" "deploy" {
  role = aws_iam_role.deploy.name
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = "ecr:GetAuthorizationToken", Resource = "*" },
    {
      Effect = "Allow"
      Action = [
        "ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:CompleteLayerUpload", "ecr:GetDownloadUrlForLayer",
        "ecr:GetRepositoryPolicy", "ecr:InitiateLayerUpload", "ecr:PutImage", "ecr:UploadLayerPart",
      ]
      Resource = [for repository in aws_ecr_repository.all : repository.arn]
    },
    {
      Effect   = "Allow"
      Action   = ["lambda:GetFunction", "lambda:GetFunctionConfiguration", "lambda:UpdateFunctionCode"]
      Resource = "arn:aws:lambda:${var.region}:${data.aws_caller_identity.me.account_id}:function:devpilot-sandbox"
    },
    {
      Effect   = "Allow"
      Action   = ["ecs:DescribeServices", "ecs:UpdateService"]
      Resource = "arn:aws:ecs:${var.region}:${data.aws_caller_identity.me.account_id}:service/devpilot/api"
    },
  ] })
}

# --- Files -------------------------------------------------------------------
# Uploaded projects and the reports of finished runs. Here and not in ../app, so they outlive the database.

resource "aws_s3_bucket" "files" {
  bucket        = "devpilot-files-${data.aws_caller_identity.me.account_id}"
  force_destroy = true # "down-base" deletes the files too
}

resource "aws_s3_bucket_public_access_block" "files" {
  bucket                  = aws_s3_bucket.files.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "files" {
  bucket = aws_s3_bucket.files.id
  rule {
    id     = "delete-old-files"
    status = "Enabled"
    filter {}
    expiration { days = 90 }
  }
}

# --- User accounts -----------------------------------------------------------
# Free for up to 10,000 people who sign in per month. Here, so accounts and passwords survive "down".

resource "aws_cognito_user_pool" "main" {
  name                     = "devpilot"
  user_pool_tier           = "ESSENTIALS" # the smallest one with the new sign-in pages
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]

  # Every run costs money, so strangers can't make their own account. "../devpilot.sh user" invites people.
  admin_create_user_config { allow_admin_create_user_only = true }

  password_policy {
    minimum_length                   = 12
    require_lowercase                = true
    require_uppercase                = true
    require_numbers                  = true
    require_symbols                  = false
    temporary_password_validity_days = 7
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }
}

resource "aws_cognito_user_pool_domain" "main" {
  # The address of the sign-in page. It has to be unique in the whole region, so a part of a hash is added.
  domain                = "devpilot-${substr(sha256(data.aws_caller_identity.me.account_id), 0, 10)}"
  user_pool_id          = aws_cognito_user_pool.main.id
  managed_login_version = 2
}

output "files_bucket" {
  value = aws_s3_bucket.files.bucket
}

output "user_pool" {
  value = {
    id     = aws_cognito_user_pool.main.id
    issuer = "https://${aws_cognito_user_pool.main.endpoint}"
    domain = "https://${aws_cognito_user_pool_domain.main.domain}.auth.${var.region}.amazoncognito.com"
  }
}

output "network" {
  value = {
    vpc             = aws_vpc.main.id
    public_subnets  = aws_subnet.public[*].id
    private_subnets = aws_subnet.private[*].id
    security_groups = { for name, group in aws_security_group.all : name => group.id }
  }
}

output "images" {
  value = { for name, repository in aws_ecr_repository.all : name => "${repository.repository_url}:latest" }
}

output "deploy_role_arn" {
  value = aws_iam_role.deploy.arn
}

output "sandbox_role_arn" {
  value = aws_iam_role.sandbox.arn
}
