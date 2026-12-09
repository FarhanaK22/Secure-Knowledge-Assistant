# Production Incident Runbook

## Severity Levels

SEV1 means a full outage or data loss affecting customers. SEV2 means a major feature is degraded for many customers. SEV3 means a minor issue with a workaround.

## First Response

For a SEV1 incident the on-call engineer must acknowledge the page within 5 minutes and open an incident channel in chat. The on-call engineer becomes the incident commander until a handover.

## Communication

Status page updates for SEV1 and SEV2 incidents are posted every 30 minutes until resolution. The incident commander approves every external update.

## Rollback Procedure

If a deployment is the suspected cause, roll back first and investigate afterwards. Run the rollback job from the deployment pipeline and verify the health dashboard for 15 minutes.

## Postmortem

A blameless postmortem is required within 5 business days of every SEV1 and SEV2 incident. The postmortem lists the timeline, the root cause and follow-up actions with owners.
