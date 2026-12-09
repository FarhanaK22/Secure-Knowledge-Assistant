# Deployment Guide

## Release Schedule

Production releases happen on Tuesdays and Thursdays. There is a deployment freeze every Friday and during the last week of December.

## Code Review

Every change needs at least two approvals, and one approver must be a code owner of the changed service. Direct pushes to the main branch are blocked.

## Canary Deployments

New versions are first deployed to 5 percent of traffic for 30 minutes. The pipeline promotes the version automatically if the error rate stays below 1 percent.

## Database Migrations

Database migrations must be backward compatible with the previous application version. Destructive migrations, such as dropping a column, are done in a separate release at least one week after the code stops using the column.
