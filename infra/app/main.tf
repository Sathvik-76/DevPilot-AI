# The running DevPilot. This costs money while it exists, so ../devpilot.sh creates and deletes it as one piece.
terraform {
  required_version = ">= 1.11"
  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 6.75" }
    random = { source = "hashicorp/random", version = "~> 3.9" }
  }
  backend "s3" {
    key          = "app.tfstate"
    use_lockfile = true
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

variable "state_bucket" {
  type = string
}

variable "models" {
  description = "Which Claude model does which job. The names are the settings app/llm.py reads."
  type        = map(string)
  default = {
    BEDROCK_MODEL_ID = "global.anthropic.claude-haiku-4-5-20251001-v1:0"
  }
}

variable "github_token" {
  description = "True when /devpilot/github-token exists (../devpilot.sh checks). Without it, reviews aren't posted on GitHub."
  type        = bool
  default     = false
}

variable "langsmith_key" {
  description = "True when /devpilot/langsmith-key exists. Without it, no traces are sent to LangSmith."
  type        = bool
  default     = false
}

variable "langsmith_endpoint" {
  description = "Each LangSmith region has its own address and refuses keys from the others (403). This is its AWS region."
  type        = string
  default     = "https://aws.api.smith.langchain.com"
}

data "terraform_remote_state" "base" {
  backend = "s3"
  config  = { bucket = var.state_bucket, key = "base.tfstate", region = var.region }
}

data "aws_caller_identity" "me" {}

locals {
  account = data.aws_caller_identity.me.account_id
  network = data.terraform_remote_state.base.outputs.network
  images  = data.terraform_remote_state.base.outputs.images
  files   = "arn:aws:s3:::${data.terraform_remote_state.base.outputs.files_bucket}"
  users   = data.terraform_remote_state.base.outputs.user_pool
  # Saved by "../devpilot.sh github-token" and "langsmith-key". Terraform only passes on their names and never reads them.
  saved_secrets = { for setting, name in merge(
    var.github_token ? { DEVPILOT_GITHUB_TOKEN = "github-token" } : {},
    var.langsmith_key ? { LANGSMITH_API_KEY = "langsmith-key" } : {},
  ) : setting => "arn:aws:ssm:${var.region}:${local.account}:parameter/devpilot/${name}" }
  # The models this account may use. The API's role allows these and no others.
  allowed_models = ["anthropic.claude-haiku-4-5-20251001-v1:0", "anthropic.claude-sonnet-4-6"]
}

# --- Secrets -----------------------------------------------------------------
# "ephemeral" and "_wo" (write-only) keep both values out of Terraform's state file.

ephemeral "random_password" "new" {
  for_each = toset(["api-key", "db-password"])
  length   = 40
  special  = false
}

resource "aws_ssm_parameter" "secret" {
  for_each         = toset(["api-key", "db-password"])
  name             = "/devpilot/${each.key}"
  type             = "SecureString"
  value_wo         = ephemeral.random_password.new[each.key].result
  value_wo_version = 1 # raise this to change both
}

# Read back what was really stored, so the database can never end up with a different password.
ephemeral "aws_ssm_parameter" "db_password" {
  arn = aws_ssm_parameter.secret["db-password"].arn
}

# --- Database ----------------------------------------------------------------

resource "aws_db_subnet_group" "main" {
  name       = "devpilot"
  subnet_ids = local.network.private_subnets
}

resource "aws_db_instance" "main" {
  identifier             = "devpilot"
  engine                 = "postgres"
  engine_version         = "17"
  instance_class         = "db.t4g.micro"
  allocated_storage      = 20
  storage_type           = "gp3"
  storage_encrypted      = true
  db_name                = "devpilot"
  username               = "devpilot"
  password_wo            = ephemeral.aws_ssm_parameter.db_password.value
  password_wo_version    = aws_ssm_parameter.secret["db-password"].value_wo_version
  db_subnet_group_name   = aws_db_subnet_group.main.name
  vpc_security_group_ids = [local.network.security_groups["database"]]
  publicly_accessible    = false
  apply_immediately      = true
  # Demo data only: no backups, and deleting the app deletes the runs and the code index.
  backup_retention_period = 0
  skip_final_snapshot     = true
}

# --- Sandbox -----------------------------------------------------------------
# Runs code nobody has read. Three walls: its own small virtual machine, no network, no usable AWS rights
# (its role is in ../base). Lambda may use a machine again, so lambda_handler.py cleans it after every run.

resource "aws_lambda_function" "sandbox" {
  function_name = "devpilot-sandbox"
  role          = data.terraform_remote_state.base.outputs.sandbox_role_arn
  package_type  = "Image"
  image_uri     = local.images["sandbox"]
  memory_size   = 2048 # Lambda gives CPU in proportion to memory: this is a bit more than one core
  timeout       = 90   # more than the 60 seconds the script gets, so we can still answer "timeout"

  vpc_config {
    subnet_ids         = local.network.private_subnets
    security_group_ids = [local.network.security_groups["sandbox"]]
  }
}

# --- API ---------------------------------------------------------------------

resource "aws_cloudwatch_log_group" "api" {
  name              = "/devpilot/api"
  retention_in_days = 7
}

data "aws_iam_policy_document" "ecs_tasks" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# Used by ECS to start the container: pull the image, write logs, read the secrets.
resource "aws_iam_role" "start" {
  name               = "devpilot-start"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks.json
}

resource "aws_iam_role_policy_attachment" "start" {
  role       = aws_iam_role.start.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "start" {
  role = aws_iam_role.start.name
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Action = "ssm:GetParameters", Resource = concat([for secret in aws_ssm_parameter.secret : secret.arn], values(local.saved_secrets))
  }] })
}

# Used by our own code while it runs: two Claude models, one embedding model, the sandbox and the files.
resource "aws_iam_role" "api" {
  name               = "devpilot-api"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks.json
}

resource "aws_iam_role_policy" "api" {
  role = aws_iam_role.api.name
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    {
      Effect = "Allow"
      Action = "bedrock:InvokeModel"
      Resource = concat(
        ["arn:aws:bedrock:us-east-1::foundation-model/amazon.titan-embed-text-v2:0"],
        [for model in local.allowed_models : "arn:aws:bedrock:us-east-1:${local.account}:inference-profile/global.${model}"],
      )
    },
    { # "global." models can run in any region, and Bedrock checks the model itself too.
      Effect   = "Allow"
      Action   = "bedrock:InvokeModel"
      Resource = flatten([for model in local.allowed_models : ["arn:aws:bedrock:us-east-1::foundation-model/${model}", "arn:aws:bedrock:::foundation-model/${model}"]])
      Condition = { StringEquals = {
        "bedrock:InferenceProfileArn" = [for model in local.allowed_models : "arn:aws:bedrock:us-east-1:${local.account}:inference-profile/global.${model}"]
      } }
    },
    { Effect = "Allow", Action = "lambda:InvokeFunction", Resource = aws_lambda_function.sandbox.arn },
    { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = "${local.files}/*" },
    # Without this right, S3 answers "access denied" instead of "no such file".
    { Effect = "Allow", Action = "s3:ListBucket", Resource = local.files },
  ] })
}

resource "aws_ecs_cluster" "main" {
  name = "devpilot"
}

resource "aws_ecs_task_definition" "api" {
  family                   = "devpilot-api"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 256
  memory                   = 512
  execution_role_arn       = aws_iam_role.start.arn
  task_role_arn            = aws_iam_role.api.arn

  container_definitions = jsonencode([{
    name         = "api"
    image        = local.images["api"]
    essential    = true
    stopTimeout  = 120 # lets running work finish before a new version takes over
    portMappings = [{ containerPort = 8000 }]
    environment = [for name, value in merge(var.models, {
      AWS_REGION        = "us-east-1" # where the app calls Bedrock: the models were tested there
      SANDBOX_REGION    = var.region
      SANDBOX_FUNCTION  = aws_lambda_function.sandbox.function_name
      FILES_REGION      = var.region
      FILES_BUCKET      = data.terraform_remote_state.base.outputs.files_bucket
      COGNITO_ISSUER    = local.users.issuer
      COGNITO_DOMAIN    = local.users.domain
      COGNITO_CLIENT_ID = aws_cognito_user_pool_client.web.id
      DATABASE_URL      = "postgresql://devpilot@${aws_db_instance.main.endpoint}/devpilot?sslmode=require"
    }, var.langsmith_key ? { LANGSMITH_ENDPOINT = var.langsmith_endpoint } : {}) : { name = name, value = value }]
    secrets = concat([
      { name = "PGPASSWORD", valueFrom = aws_ssm_parameter.secret["db-password"].arn }, # the Postgres driver reads this name
      { name = "API_KEY", valueFrom = aws_ssm_parameter.secret["api-key"].arn },
    ], [for setting, arn in local.saved_secrets : { name = setting, valueFrom = arn }])
    healthCheck = {
      command     = ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=3)"]
      interval    = 10
      timeout     = 5
      retries     = 3
      startPeriod = 60
    }
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.api.name
        awslogs-region        = var.region
        awslogs-stream-prefix = "api"
      }
    }
  }])
}

# API Gateway finds the running container through this directory, so we need no load balancer ($16 a month and up).
resource "aws_service_discovery_private_dns_namespace" "main" {
  name = "devpilot.internal"
  vpc  = local.network.vpc
}

resource "aws_service_discovery_service" "api" {
  name          = "api"
  force_destroy = true
  dns_config {
    namespace_id = aws_service_discovery_private_dns_namespace.main.id
    dns_records {
      type = "SRV" # holds the address and the port
      ttl  = 10
    }
  }
}

resource "aws_ecs_service" "api" {
  name                  = "api"
  cluster               = aws_ecs_cluster.main.id
  task_definition       = aws_ecs_task_definition.api.arn
  desired_count         = 1
  launch_type           = "FARGATE"
  wait_for_steady_state = true

  network_configuration {
    subnets          = local.network.public_subnets
    security_groups  = [local.network.security_groups["api"]]
    assign_public_ip = true # only to call out. The security group lets nobody in except API Gateway.
  }

  service_registries {
    registry_arn = aws_service_discovery_service.api.arn
    port         = 8000
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  depends_on = [aws_iam_role_policy.start, aws_iam_role_policy_attachment.start, aws_iam_role_policy.api]
}

# --- Public address ----------------------------------------------------------

resource "aws_apigatewayv2_api" "main" {
  name          = "devpilot"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_vpc_link" "main" {
  name               = "devpilot"
  subnet_ids         = local.network.public_subnets
  security_group_ids = [local.network.security_groups["gateway"]]
}

resource "aws_apigatewayv2_integration" "api" {
  api_id                 = aws_apigatewayv2_api.main.id
  integration_type       = "HTTP_PROXY"
  integration_method     = "ANY"
  integration_uri        = aws_service_discovery_service.api.arn
  connection_type        = "VPC_LINK"
  connection_id          = aws_apigatewayv2_vpc_link.main.id
  payload_format_version = "1.0"
}

resource "aws_apigatewayv2_route" "all" {
  api_id    = aws_apigatewayv2_api.main.id
  route_key = "$default"
  target    = "integrations/${aws_apigatewayv2_integration.api.id}"
}

resource "aws_apigatewayv2_stage" "main" {
  api_id      = aws_apigatewayv2_api.main.id
  name        = "$default"
  auto_deploy = true
  default_route_settings {
    throttling_rate_limit  = 10 # requests per second
    throttling_burst_limit = 20
  }
}

# --- Sign-in -----------------------------------------------------------------
# The accounts are in ../base. This part knows DevPilot's address, and that is a new one after every "up".

resource "aws_cognito_user_pool_client" "web" {
  name                                 = "web"
  user_pool_id                         = local.users.id
  generate_secret                      = false # a web page can't keep a secret. PKCE protects the sign-in instead.
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email"]
  supported_identity_providers         = ["COGNITO"]
  callback_urls                        = ["${aws_apigatewayv2_api.main.api_endpoint}/"]
  logout_urls                          = ["${aws_apigatewayv2_api.main.api_endpoint}/"]
  prevent_user_existence_errors        = "ENABLED"
  access_token_validity                = 1
  id_token_validity                    = 1
  refresh_token_validity               = 1
  token_validity_units {
    access_token  = "hours"
    id_token      = "hours"
    refresh_token = "days"
  }
}

# Without a style, Cognito shows no sign-in page for this client.
resource "aws_cognito_managed_login_branding" "web" {
  user_pool_id                = local.users.id
  client_id                   = aws_cognito_user_pool_client.web.id
  use_cognito_provided_values = true
}

output "url" {
  value = aws_apigatewayv2_api.main.api_endpoint
}
