# DataSpeakAI Helm Chart (VPC / Kubernetes Portability)

This chart is an additive enterprise VPC deployment target alongside the existing `4 GB` Lightsail `docker-compose.prod.yml` setup.

## Install

```bash
helm upgrade --install dataspeak deploy/helm/dataspeak \
  --namespace dataspeak --create-namespace \
  --set existingSecret=dataspeak-prod-secrets \
  --set postgresql.enabled=false
```

## Upgrade & Rollback

```bash
# Upgrade
helm upgrade dataspeak deploy/helm/dataspeak -n dataspeak -f values.prod.yaml

# Rollback to previous release
helm rollback dataspeak -n dataspeak
```
