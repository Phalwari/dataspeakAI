# CloudPulse SOC2 Type II Access Control Policy
## Role-Based Database Access
- Billing team members may access `cloudpulse_billing` (PostgreSQL) only.
- Product team members may access `cloudpulse_telemetry` (MongoDB) only.
- Executive viewers have dashboard read-only access with zero direct database grants.
- Customer contact PII (email, phone) must never be sent unmasked to external LLM APIs.
