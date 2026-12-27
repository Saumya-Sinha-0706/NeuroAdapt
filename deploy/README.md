# Staging and production release

The release workflow deploys Linux AMD64 containers to AWS ECS Fargate. Each environment has its own ECS cluster, network, RDS PostgreSQL database, ElastiCache for Redis OSS replication group, S3 bucket, IAM task roles, Secrets Manager entries, and HTTPS hostname. One AWS account and region can host both environments. They share the three immutable ECR repositories so production can pull the same image digests as staging.

## Provision staging

1. Create immutable ECR repositories `neuroadapt/web`, `neuroadapt/api`, and `neuroadapt/worker`. Retain images needed by current and rollback task definitions. Enable image scanning. Use the `neuroadapt-staging` ECS cluster name and create services named `neuroadapt-staging-api`, `neuroadapt-staging-worker`, and `neuroadapt-staging-web`.
2. Use a VPC with DNS resolution and DNS hostnames enabled. Put an internet-facing application load balancer in public subnets in two availability zones. Run ECS tasks in private subnets without public IPs. Provide NAT egress for image pulls, model providers, and Docling model downloads, or use VPC endpoints for AWS services with NAT egress for model access. Give the web security group inbound TCP 3000 from the load balancer only, and the API security group inbound TCP 8000 from web only. Allow TCP 5432 and 6379 on the data security groups from API and worker only. Give the worker no inbound rules. Register the API in Cloud Map with an A record and a short TTL, for example `api.staging.neuroadapt.internal`.
3. Attach a same-region ACM certificate for the staging hostname to the load balancer, redirect HTTP to HTTPS, and point DNS at the load balancer. Use an IP target group for the web service on port 3000 with path `/` and an idle timeout of at least 120 seconds for uploads and guide requests. Disable load balancer access logs and keep request URL logging off in any CDN, proxy, tracing middleware, or browser analytics. Student link paths contain access tokens. Use aggregate load balancer metrics for errors.
4. Create a private PostgreSQL 17 instance with encrypted storage, TLS required, and automated backups. Create the application database and a dedicated login that owns the application schema for the migration command. Use a separate RDS administrator account. Create a private cluster-mode-disabled Redis OSS replication group with encryption at rest, TLS required, AUTH enabled, and a `noeviction` parameter group. Use its primary endpoint. Queue jobs require access to one Redis primary.
5. Create a private S3 bucket with all four Block Public Access settings, bucket-owner-enforced object ownership, encryption, and versioning. Use an environment-specific API and worker task role. Grant `s3:GetObject` and `s3:PutObject` on the environment bucket's object ARN. Add bucket-level and object-version permissions to operator roles as needed for imports and recovery. Leave `S3_ENDPOINT_URL` and static AWS credentials unset. The SDK uses the ECS task role.
6. Create CloudWatch log groups for the three containers and enable Container Insights for task CPU and memory. Configure an ECS execution role with ECR pull, CloudWatch log delivery, and `secretsmanager:GetSecretValue` for the specific secrets it injects. Give it `kms:Decrypt` when the secrets use a customer-managed key. Enable ECS Exec for API administration and give the API task role the required SSM message-channel permissions. Restrict ECS Exec to operators. Use the ECS console or register task definitions with the settings below.

| Task family suffix and container name | Fargate CPU and memory to start staging | Container and service settings |
| --- | --- | --- |
| `web` | 0.5 vCPU, 1 GiB | Port 3000, image default command, load balancer target, web security group. |
| `api` | 1 vCPU, 2 GiB | Port 8000, image default command, private Cloud Map record, API security group. Use a Python health check that requests `http://127.0.0.1:8000/health`. |
| `worker` | 2 vCPU, 8 GiB | Image default command, worker security group, no load balancer. Set container stop timeout to 120 seconds. Keep one task running continuously. |

Use `awsvpc` networking, Fargate Linux/X86_64, and the `awslogs` log driver on all tasks. Use a rolling ECS deployment with the circuit breaker and rollback enabled. On first setup, register a task definition per service with its final environment, ports, roles, and log settings. A placeholder image such as `public.ecr.aws/docker/library/busybox:stable` is sufficient for the initial definitions if the services start at desired count zero. The first release registers the real images, migrates using the API task definition, and starts the services. Configure an API health check start period of at least 15 seconds. Put staging-created teachers and uploaded files only in staging.

| Containers | Task environment | ECS Secrets Manager references |
| --- | --- | --- |
| Web | `HOST=0.0.0.0`, `PORT=3000`, `ORIGIN=https://<staging-hostname>`, `API_BASE_URL=http://api.staging.neuroadapt.internal:8000`, `BODY_SIZE_LIMIT=52428800` | None |
| API and worker | `POSTGRES_HOST`, `POSTGRES_PORT=5432`, `POSTGRES_USER`, `POSTGRES_DB`, `PGSSLMODE=verify-full`, `PGSSLROOTCERT=/usr/local/share/rds-ca.pem`, `S3_BUCKET`, `AWS_DEFAULT_REGION`, `NEUROADAPT_ENVIRONMENT=staging` | `POSTGRES_PASSWORD` and `REDIS_URL`. Use `rediss://:<URL-encoded-auth-token>@<primary-endpoint>:6379/0?ssl_cert_reqs=required&ssl_check_hostname=true`. |
| API, if using assisted writing or review | `GUIDE_MODEL`, `GUIDE_MODEL_URL`, `PRACTICE_REVIEW_MODEL`, `PRACTICE_REVIEW_URL` | `GUIDE_MODEL_TOKEN` and `PRACTICE_REVIEW_TOKEN` where required. Use environment-specific provider keys and usage budgets. |
| Worker | `DOCLING_FORMULA_ENRICHMENT=false` for the initial benchmark | None beyond the shared backend secrets |

The API and worker must use the same PostgreSQL database, Redis database, and bucket within an environment. The worker downloads Docling's model files on a cold start. Measure a fresh worker and a warm worker. Keep the cache on task-local storage initially. If cold starts are too expensive, mount a private, environment-specific EFS access point with ECS task-role authorization and permissions for the container user at `/home/neuroadapt/.cache`.

## GitHub release configuration

Create GitHub environments `staging` and `production`. Restrict deployment branches to `main`. Require a human reviewer on the production environment where the repository plan supports it. Use GitHub OIDC roles with exact subjects `repo:Saumya-Sinha-0706/NeuroAdapt:environment:staging` and `repo:Saumya-Sinha-0706/NeuroAdapt:environment:production`, and audience `sts.amazonaws.com`. Set `AWS_REGION`, `AWS_RELEASE_ROLE_ARN`, `ECS_CLUSTER`, and `SITE_ORIGIN` as environment variables in each GitHub environment. Use an HTTPS origin without a trailing slash.

Scope the roles to their own clusters and services for ECS describe, run, and update operations. Allow task definition registration and description and `iam:PassRole` only for the environment's task and execution roles with the ECS tasks service condition. Only staging needs ECR login, push, and image description access. ECS execution roles pull images in both environments. Regular CI has no deploy credentials.

After the approved push and successful push CI, manually dispatch **Release** with `target=staging` from `main`. The workflow builds and pushes three SHA-tagged images, then records their digests. It runs `alembic upgrade head` as a separate ECS task and checks the container exit code before updating the services. It checks the public HTTPS homepage after ECS stabilizes. Keep the run ID, commit SHA, and image manifest with staging evidence. For later releases, pause teacher uploads and wait for active worker jobs to finish before switching worker tasks. Use forward-compatible migrations during rolling releases so old tasks can keep serving while the schema advances.

Provision the first teacher from a trusted workstation with the AWS CLI and Session Manager plugin.

```sh
aws ecs execute-command --cluster neuroadapt-staging --task "$API_TASK_ARN" \
  --container api --interactive --command "python -m neuroadapt.teacher create staging-teacher"
```

Use the running API task ARN from the ECS cluster. Enter the password at the prompt and keep it in the team's password manager.

## Hosted verification and capacity

Record the staging run ID, commit SHA, host, browser and phone versions, and result for each check. Capture evidence without passwords, bearer tokens, or student links. Use the licensed editions listed in the main README and preserve their source and figure credits.

- Open a clean desktop browser and sign in as the staging teacher. Upload an openly licensed chapter. Record file size, page count, time from upload to ready, and whether its worker cache was cold. Open an extracted block and check its page and highlight against the original. Generate a study guide and practice, review flagged passages, approve the items, and publish.
- Open the private link on a phone without the teacher session. Use the reading settings, reload to verify persistence, read a section aloud, answer a practice question, and open its cited passage. Submit a report. Verify it appears in the teacher's publication activity and resolve it.
- Revoke the link. Reload the link and an already copied source passage address. Verify both lose access and a new report cannot be sent. Check that a different valid link still works.
- In staging only, upload a truncated PDF with a valid PDF header to force a failed job. Verify the failure appears and **Retry parsing** queues another attempt, which fails again for the same damaged bytes. Follow with a valid upload and confirm it reaches ready.
- Process the biology, history, and maths sample PDFs using the intended production formula setting. Record cold and warm processing times and the maximum task memory in Container Insights. In the worker logs, match `ProcessingTime` and `WorkerPeakMemory` metrics by chapter ID and attempt. The peak process metric covers the parsing child, so use task memory as the capacity measurement. Watch queue depth while submitting a representative burst. Keep capacity headroom for the largest measured sample and choose the worker task size and count from these results. Production sizing is pending this measurement.

## Release and operate production

Provision the same topology under `neuroadapt-production`, with the staging benchmark's worker sizing, separate secrets and storage, and a production certificate and domain. Enable RDS deletion protection, at least 14 days of automated backups, a final snapshot policy, and S3 versioning. Verify the most recent recoverable time and rehearse a restore in isolation before release.

After the hosted staging checks pass, dispatch **Release** from `main` with `target=production` and the recorded staging run ID. Approve the production environment only after reviewing the staged evidence. The workflow pulls the staged image manifest from that successful run and deploys the same digests. Repeat the release checkpoint with an openly licensed chapter in production. A teacher should upload, verify, approve, and publish it. A student should use the private link on a phone, change reading settings, answer a question, and open the supporting passage.

Create a CloudWatch dashboard and alerts for the web target and ALB 5xx counts, unhealthy web targets, ECS worker running task count and memory, and the `NeuroAdapt` metrics dimensioned by `Environment`. Track `ApiErrors`, `FailedJobs`, `ProcessingTime`, `QueueDepth`, `ModelRequests`, `ModelErrors`, `ModelInputTokens`, and `ModelOutputTokens`. Cross-check token usage and spend with the provider dashboard, since a provider may omit token counts. Start with alerts when the worker has no running tasks, a parsing job fails, 5xx errors recur, or the queue grows over several samples. Route alerts to the operator responsible for releases.

Schedule a private EventBridge Scheduler Fargate task every five minutes using the API task's network configuration and a container override of `["python", "-m", "neuroadapt.metrics"]` for container `api`. It reports `QueueDepth` even while the worker is busy. Grant its scheduler role `ecs:RunTask` for the selected API task family and pass-role access to the API task and execution roles. Use an active API task-definition revision and update that reference whenever secrets, roles, or networking change. Alarm on missing queue samples as well as sustained depth. ECS Exec on the API task can run the same command for a spot check.

## Application rollback and data restore

Download `previous-task-definitions` from the release run. Use the recorded full task-definition ARNs and verify those ECR digests still exist. Before rollback, check whether the previous application revision can read and write the upgraded schema. For a compatible schema, pause uploads, wait for active parsing jobs to finish, and update the three services to the prior task definitions. Do not run migrations on application rollback.

```sh
for service in api worker web; do
  task=$(jq -er --arg service "$service" '.[$service]' previous-tasks.json)
  aws ecs update-service --cluster "$ECS_CLUSTER" --service "$ECS_CLUSTER-$service" --task-definition "$task"
  aws ecs wait services-stable --cluster "$ECS_CLUSTER" --services "$ECS_CLUSTER-$service"
  actual=$(aws ecs describe-services --cluster "$ECS_CLUSTER" --services "$ECS_CLUSTER-$service" \
    --query 'services[0].taskDefinition' --output text)
  test "$actual" = "$task" || exit 1
done
```

Run the HTTPS and teacher/student smoke checks after rolling back. If the change requires restoring the database, take the site into maintenance first. Preserve a snapshot of the current database, then use RDS point-in-time recovery to a new private instance at the chosen timestamp. Validate its schema, publications, and source object references in isolation. Restore matching S3 object versions if needed. Use a fresh Redis queue for the recovered database and review in-flight chapters before requeueing them through **Retry parsing** after the application reconciles their missing jobs. Compare link revocations and report changes made after the restore point, and reapply required revocations before serving restored data. Update API, worker, and scheduler task definitions to the recovered PostgreSQL endpoint, queue, and secrets. Recheck the site before reopening it and retain the displaced database until recovery is verified.

- [Amazon ECS service discovery](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/service-discovery.html)
- [RDS PostgreSQL TLS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/PostgreSQL.Concepts.General.SSL.html)
- [ElastiCache in-transit encryption](https://docs.aws.amazon.com/AmazonElastiCache/latest/dg/in-transit-encryption.html)
- [GitHub OIDC for AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws)
