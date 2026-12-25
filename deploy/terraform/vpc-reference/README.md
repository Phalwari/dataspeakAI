# DataSpeakAI Terraform VPC Reference

Reference AWS VPC topology for regulated enterprise deployments using `deploy/helm/dataspeak/`:
- Private subnets for EKS API/Celery pods, RDS PostgreSQL, and ElastiCache Redis
- Public subnets with a single NAT gateway for outbound egress
- Security groups restricting ports `5432` and `6379` exclusively to EKS node security groups
