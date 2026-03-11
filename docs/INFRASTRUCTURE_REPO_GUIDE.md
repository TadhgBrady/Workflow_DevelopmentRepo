# Infrastructure Repository Guide

This document defines what lives in the infrastructure repository, why it is
separate from the deployment repo, and the concrete steps to build a barebones
version that provisions AWS resources for the Year 4 Project.

---

## Purpose

The infrastructure repo answers one question:
**"Does the environment exist and is the platform healthy?"**

It owns every AWS and cluster-level resource that must exist *before* the
application can be deployed. It does **not** contain application manifests,
image tags, or anything related to which version of the app is running.

---

## Repo Structure (Barebones)

```
yr4-projectinfrastructurerepo/
├── README.md                       # Repo purpose, prerequisites, usage
├── .gitlab-ci.yml                  # Infra pipeline (fmt → validate → plan → apply)
│
├── modules/                        # Reusable Terraform modules
│   ├── vpc/
│   │   ├── main.tf                 # VPC, subnets, NAT, route tables
│   │   ├── variables.tf
│   │   └── outputs.tf
│   ├── eks/
│   │   ├── main.tf                 # EKS cluster, node groups, OIDC provider
│   │   ├── variables.tf
│   │   └── outputs.tf
│   ├── rds/
│   │   ├── main.tf                 # RDS Postgres for each domain DB
│   │   ├── variables.tf
│   │   └── outputs.tf
│   ├── ecr/
│   │   ├── main.tf                 # ECR repos for each microservice image
│   │   ├── variables.tf
│   │   └── outputs.tf
│   └── iam/
│       ├── main.tf                 # IAM roles, IRSA for service accounts
│       ├── variables.tf
│       └── outputs.tf
│
├── environments/                   # Per-environment root configs
│   ├── dev/
│   │   ├── main.tf                 # Calls modules with dev sizing
│   │   ├── variables.tf
│   │   ├── terraform.tfvars        # Dev-specific values
│   │   ├── backend.tf              # S3 state backend for dev
│   │   └── outputs.tf
│   ├── staging/
│   │   ├── main.tf
│   │   ├── variables.tf
│   │   ├── terraform.tfvars
│   │   ├── backend.tf
│   │   └── outputs.tf
│   └── prod/
│       ├── main.tf
│       ├── variables.tf
│       ├── terraform.tfvars
│       ├── backend.tf
│       └── outputs.tf
│
└── scripts/
    ├── bootstrap-state.sh          # One-time: create S3 bucket + DynamoDB for TF state
    └── kubeconfig.sh               # Generate kubeconfig after EKS creation
```

---

## What Each Section Contains

### 1. VPC Module

Creates the network foundation that everything else sits inside.

| Resource                | Purpose                                      |
|-------------------------|----------------------------------------------|
| VPC                     | Isolated network for the project             |
| Public subnets (2+ AZ) | For load balancers and NAT gateways          |
| Private subnets (2+ AZ)| For EKS nodes and RDS instances              |
| NAT Gateway             | Outbound internet for private subnets        |
| Internet Gateway        | Inbound for public subnets                   |
| Route tables            | Traffic routing between subnets and internet |

### 2. EKS Module

Creates the Kubernetes cluster your app deploys into.

| Resource                     | Purpose                                          |
|------------------------------|--------------------------------------------------|
| EKS cluster                  | Managed control plane                            |
| Managed node group           | Worker nodes (t3.medium for dev, t3.large prod)  |
| OIDC provider                | Enables IAM Roles for Service Accounts (IRSA)    |
| aws-auth ConfigMap           | Maps IAM roles to Kubernetes RBAC                |
| Cluster security group       | Network rules for control plane ↔ nodes          |
| EKS add-ons                  | CoreDNS, kube-proxy, vpc-cni, ebs-csi-driver     |

### 3. RDS Module

Creates managed Postgres databases outside the cluster.

| Resource                | Purpose                                             |
|-------------------------|-----------------------------------------------------|
| RDS Postgres instance   | Persistent database (one per domain or shared)      |
| DB subnet group         | Places RDS in private subnets                       |
| Security group          | Allows traffic only from EKS node security group    |
| Parameter group         | Postgres tuning (optional)                          |
| Secrets Manager secret  | Stores DB credentials, referenced by K8s ExternalSecret |

### 4. ECR Module

Creates container registries for your Docker images.

| Resource                | Purpose                                         |
|-------------------------|------------------------------------------------|
| ECR repository per svc  | auth-service, frontend, user-bl-service, etc.  |
| Lifecycle policy        | Auto-expire old untagged images                |
| Repository policy       | Allow EKS nodes to pull images                 |

### 5. IAM Module

Creates roles and policies for cluster-level access.

| Resource                        | Purpose                                       |
|---------------------------------|-----------------------------------------------|
| EKS cluster role                | Allows EKS to manage AWS resources            |
| Node group role                 | Allows worker nodes to pull images, use EBS   |
| IRSA roles per service          | Pod-level AWS access (e.g., Secrets Manager)  |
| CI/CD deploy role               | Allows GitLab runner to run kubectl/helm      |

---

## Environment Sizing

| Parameter             | Dev           | Staging         | Prod             |
|-----------------------|---------------|-----------------|------------------|
| EKS node count        | 1–2           | 2               | 3+ (autoscaling) |
| Node instance type    | t3.medium     | t3.medium       | t3.large         |
| RDS instance class    | db.t3.micro   | db.t3.small     | db.t3.medium     |
| RDS multi-AZ          | No            | No              | Yes              |
| NAT gateways          | 1             | 1               | 2 (HA)           |

---

## GitLab CI Pipeline for Infrastructure

Create `.gitlab-ci.yml` in the infrastructure repo:

```yaml
stages:
  - validate
  - plan
  - apply
  - destroy          # Manual, staging only

variables:
  TF_ROOT: "environments/${ENVIRONMENT}"

# ── Validate ──────────────────────────────────────────
terraform-validate:
  stage: validate
  image:
    name: hashicorp/terraform:1.7
    entrypoint: [""]
  script:
    - cd $TF_ROOT
    - terraform init -backend=false
    - terraform fmt -check -recursive
    - terraform validate
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
    - if: $CI_COMMIT_BRANCH == "main"

# ── Plan ──────────────────────────────────────────────
terraform-plan:
  stage: plan
  image:
    name: hashicorp/terraform:1.7
    entrypoint: [""]
  script:
    - cd $TF_ROOT
    - terraform init
    - terraform plan -out=tfplan
  artifacts:
    paths:
      - ${TF_ROOT}/tfplan
    expire_in: 1 hour
  rules:
    - if: $CI_COMMIT_BRANCH == "main"

# ── Apply (manual for staging/prod) ──────────────────
terraform-apply:
  stage: apply
  image:
    name: hashicorp/terraform:1.7
    entrypoint: [""]
  script:
    - cd $TF_ROOT
    - terraform init
    - terraform apply -auto-approve tfplan
  dependencies:
    - terraform-plan
  rules:
    - if: $CI_COMMIT_BRANCH == "main" && $ENVIRONMENT == "dev"
      when: on_success          # Auto-apply for dev
    - if: $CI_COMMIT_BRANCH == "main"
      when: manual              # Manual approval for staging/prod
  environment:
    name: $ENVIRONMENT

# ── Destroy staging (manual, on-demand) ───────────────
terraform-destroy-staging:
  stage: destroy
  image:
    name: hashicorp/terraform:1.7
    entrypoint: [""]
  variables:
    ENVIRONMENT: staging
    TF_ROOT: "environments/staging"
  script:
    - cd $TF_ROOT
    - terraform init
    - terraform destroy -auto-approve
  when: manual
  rules:
    - if: $CI_COMMIT_BRANCH == "main"
  environment:
    name: staging
    action: stop
```

To run per-environment, trigger the pipeline with `ENVIRONMENT` set:
- `ENVIRONMENT=dev` → auto-applies on merge to main
- `ENVIRONMENT=staging` → plans automatically, requires manual click to apply
- `ENVIRONMENT=prod` → plans automatically, requires manual click to apply

---

## Steps to Create the Barebones Repo

### Step 1 — Bootstrap remote state

Before any Terraform runs, you need an S3 bucket and DynamoDB table for state
locking. Run this once manually or via a bootstrap script:

```bash
aws s3api create-bucket \
  --bucket yr4-project-tf-state \
  --region eu-west-1 \
  --create-bucket-configuration LocationConstraint=eu-west-1

aws dynamodb create-table \
  --table-name yr4-project-tf-locks \
  --attribute-definitions AttributeName=LockID,AttributeType=S \
  --key-schema AttributeName=LockID,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST
```

### Step 2 — Create the VPC module

Start with the network. Everything else depends on VPC and subnet IDs.

```hcl
# modules/vpc/main.tf (minimal)
variable "project_name" { type = string }
variable "environment"  { type = string }
variable "vpc_cidr"     { default = "10.0.0.0/16" }

module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "~> 5.0"

  name = "${var.project_name}-${var.environment}"
  cidr = var.vpc_cidr

  azs             = ["eu-west-1a", "eu-west-1b"]
  private_subnets = ["10.0.1.0/24", "10.0.2.0/24"]
  public_subnets  = ["10.0.101.0/24", "10.0.102.0/24"]

  enable_nat_gateway   = true
  single_nat_gateway   = var.environment != "prod"
  enable_dns_hostnames = true

  tags = {
    Environment = var.environment
    Project     = var.project_name
  }
}

output "vpc_id"          { value = module.vpc.vpc_id }
output "private_subnets" { value = module.vpc.private_subnets }
output "public_subnets"  { value = module.vpc.public_subnets }
```

### Step 3 — Create the EKS module

```hcl
# modules/eks/main.tf (minimal)
variable "project_name"    { type = string }
variable "environment"     { type = string }
variable "vpc_id"          { type = string }
variable "private_subnets" { type = list(string) }
variable "node_count"      { default = 2 }
variable "instance_type"   { default = "t3.medium" }

module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "~> 20.0"

  cluster_name    = "${var.project_name}-${var.environment}"
  cluster_version = "1.29"

  vpc_id     = var.vpc_id
  subnet_ids = var.private_subnets

  eks_managed_node_groups = {
    default = {
      desired_size  = var.node_count
      min_size      = 1
      max_size      = var.node_count * 2
      instance_types = [var.instance_type]
    }
  }

  cluster_addons = {
    coredns    = { most_recent = true }
    kube-proxy = { most_recent = true }
    vpc-cni    = { most_recent = true }
  }

  tags = {
    Environment = var.environment
    Project     = var.project_name
  }
}

output "cluster_name"     { value = module.eks.cluster_name }
output "cluster_endpoint" { value = module.eks.cluster_endpoint }
output "oidc_provider_arn" { value = module.eks.oidc_provider_arn }
```

### Step 4 — Create the dev environment root

```hcl
# environments/dev/main.tf
module "vpc" {
  source       = "../../modules/vpc"
  project_name = "yr4-project"
  environment  = "dev"
}

module "eks" {
  source          = "../../modules/eks"
  project_name    = "yr4-project"
  environment     = "dev"
  vpc_id          = module.vpc.vpc_id
  private_subnets = module.vpc.private_subnets
  node_count      = 1
  instance_type   = "t3.medium"
}
```

```hcl
# environments/dev/backend.tf
terraform {
  backend "s3" {
    bucket         = "yr4-project-tf-state"
    key            = "dev/terraform.tfstate"
    region         = "eu-west-1"
    dynamodb_table = "yr4-project-tf-locks"
    encrypt        = true
  }
}
```

### Step 5 — Copy and adjust for staging and prod

Duplicate the dev environment root into `environments/staging/` and
`environments/prod/`. Change:
- `backend.tf` → state key (`staging/terraform.tfstate`, `prod/terraform.tfstate`)
- `main.tf` → sizing variables (node count, instance type, multi-AZ)

### Step 6 — Add RDS and ECR when ready

These are not day-one blockers. Start with VPC + EKS so the cluster exists.
Add RDS when you move databases off in-cluster Postgres. Add ECR if you migrate
from Docker Hub to AWS-native image storage.

### Step 7 — Connect GitLab runner to AWS

Add these CI/CD variables to the infrastructure repo in GitLab:

| Variable              | Value                              | Protected | Masked |
|-----------------------|------------------------------------|-----------|--------|
| `AWS_ACCESS_KEY_ID`   | IAM user or role key               | Yes       | Yes    |
| `AWS_SECRET_ACCESS_KEY` | IAM user or role secret          | Yes       | Yes    |
| `AWS_DEFAULT_REGION`  | `eu-west-1`                        | No        | No     |

Or use OIDC federation with GitLab to avoid long-lived credentials entirely.

### Step 8 — Bring staging up and down on demand

Use the `terraform-destroy-staging` job to tear down staging when not in use.
To bring it back, re-run the pipeline with `ENVIRONMENT=staging` and approve
the apply step.

---

## Interaction With Other Repos

```
Development repo                  Infrastructure repo              Deployment repo
─────────────────                 ────────────────────             ─────────────────
 source + CI                       AWS platform                    K8s app manifests

 lint → test → build               terraform plan → apply          promote image tag
 push image to registry            creates VPC, EKS, RDS           apply Kustomize overlay
                                   outputs: cluster endpoint,      kubectl apply -k
                                   DB endpoints, ECR URLs
                                                                   uses cluster from infra
                                                                   uses DB endpoints from infra
```

The infrastructure repo must run first and output values (cluster name, DB
endpoint, etc.) that the deployment repo consumes. You can pass these via:
- Terraform outputs written to a known S3 path or GitLab artifact
- GitLab CI/CD variables set manually or by the infra pipeline
- AWS SSM Parameter Store (recommended — infra writes, deployment reads)

---

## When to Change Each Repo

| Change                          | Which repo?      |
|---------------------------------|------------------|
| Add a new microservice          | Development      |
| Change an image tag / promote   | Deployment       |
| Add a new K8s Deployment/Svc    | Deployment       |
| Resize EKS cluster              | Infrastructure   |
| Add a new RDS database          | Infrastructure   |
| Change VPC CIDR or subnets      | Infrastructure   |
| Add IAM role for a service      | Infrastructure   |
| Install cluster-level add-on    | Infrastructure   |
| Add Playwright tests            | Development      |
| Scale app replicas              | Deployment       |
