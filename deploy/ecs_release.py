"""Deploy three immutable ECR images to an existing NeuroAdapt ECS environment."""

import argparse
import json
from pathlib import Path
import re
import subprocess
from time import monotonic, sleep


SERVICES = ("api", "worker", "web")
TASK_FIELDS = (
    "family", "taskRoleArn", "executionRoleArn", "networkMode", "containerDefinitions",
    "volumes", "placementConstraints", "requiresCompatibilities", "cpu", "memory",
    "runtimePlatform", "ephemeralStorage", "pidMode", "ipcMode", "proxyConfiguration",
    "inferenceAccelerators", "enableFaultInjection",
)


def aws(*args):
    result = subprocess.run(
        ["aws", *args, "--output", "json", "--no-cli-pager"],
        check=True, capture_output=True, text=True,
    )
    return json.loads(result.stdout) if result.stdout.strip() else None


def load_images(path, revision, registry):
    release = json.loads(Path(path).read_text(encoding="utf-8"))
    if not re.fullmatch(r"[a-f0-9]{40}", revision) or release["revision"] != revision:
        raise ValueError("Image manifest does not match the selected Git revision.")
    images = release["images"]
    for service in SERVICES:
        repository = re.escape(f"{registry}/neuroadapt/{service}")
        if not re.fullmatch(rf"{repository}@sha256:[a-f0-9]{{64}}", images[service]):
            raise ValueError(f"Expected an immutable ECR digest for {service}.")
    return images


def get_services(cluster):
    names = [f"{cluster}-{service}" for service in SERVICES]
    response = aws("ecs", "describe-services", "--cluster", cluster, "--services", *names)
    services = {item["serviceName"]: item for item in response["services"] if item["status"] == "ACTIVE"}
    if set(services) != set(names) or response["failures"]:
        raise RuntimeError("Create all three ECS services before deploying.")
    for name, service in services.items():
        deployments = service["deployments"]
        if len(deployments) != 1 or service["runningCount"] != service["desiredCount"]:
            raise RuntimeError(f"{name} is still changing. Wait for the current deployment.")
    return {role: services[f"{cluster}-{role}"] for role in SERVICES}


def register_task(previous, service, image):
    data = aws("ecs", "describe-task-definition", "--task-definition", previous)["taskDefinition"]
    task = {key: data[key] for key in TASK_FIELDS if key in data}
    containers = [container for container in task["containerDefinitions"] if container["name"] == service]
    if len(containers) != 1:
        raise RuntimeError(f"Expected a container named {service} in {previous}.")
    containers[0]["image"] = image
    result = aws("ecs", "register-task-definition", "--cli-input-json", json.dumps(task))
    return result["taskDefinition"]["taskDefinitionArn"]


def migrate(cluster, api, task_definition):
    result = aws(
        "ecs", "run-task", "--cluster", cluster, "--launch-type", "FARGATE",
        "--network-configuration", json.dumps(api["networkConfiguration"]),
        "--task-definition", task_definition, "--started-by", "neuroadapt-release-migration",
        "--overrides", json.dumps({"containerOverrides": [{
            "name": "api", "command": ["alembic", "upgrade", "head"],
        }]}),
    )
    if result["failures"] or len(result["tasks"]) != 1:
        raise RuntimeError("ECS could not start the migration task.")
    task_arn = result["tasks"][0]["taskArn"]
    print(f"Migration task {task_arn}", flush=True)
    deadline = monotonic() + 600
    while monotonic() < deadline:
        task = aws("ecs", "describe-tasks", "--cluster", cluster, "--tasks", task_arn)["tasks"][0]
        if task["lastStatus"] == "STOPPED":
            if any(container["name"] == "api" and container.get("exitCode") == 0
                   for container in task["containers"]):
                return
            raise RuntimeError("Migration failed. See the API task logs before retrying.")
        sleep(10)
    raise TimeoutError("Migration may still be running. Inspect its ECS task before retrying.")


def deploy(cluster, services, definitions):
    for role in SERVICES:
        service = services[role]
        desired = max(1, service["desiredCount"])
        name = service["serviceName"]
        expected = definitions[role]
        print(f"Deploying {name} with {expected}", flush=True)
        aws("ecs", "update-service", "--cluster", cluster, "--service", name,
            "--desired-count", str(desired), "--task-definition", expected)
        deadline = monotonic() + 900
        while monotonic() < deadline:
            current = aws("ecs", "describe-services", "--cluster", cluster, "--services", name)["services"][0]
            deployments = current["deployments"]
            primary = next((item for item in deployments if item["status"] == "PRIMARY"), {})
            if primary.get("taskDefinition") != expected or primary.get("rolloutState") == "FAILED":
                raise RuntimeError(f"{name} failed to deploy the selected revision.")
            if (len(deployments) == 1 and primary.get("rolloutState") == "COMPLETED"
                    and current["runningCount"] == desired):
                break
            sleep(10)
        else:
            raise TimeoutError(f"{name} did not stabilize. Check ECS deployment events.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cluster", required=True)
    parser.add_argument("--registry", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args()

    images = load_images(args.manifest, args.revision, args.registry)
    services = get_services(args.cluster)
    previous = {role: services[role]["taskDefinition"] for role in SERVICES}
    Path("previous-tasks.json").write_text(json.dumps(previous, indent=2) + "\n", encoding="utf-8")
    definitions = {role: register_task(previous[role], role, images[role]) for role in SERVICES}
    migrate(args.cluster, services["api"], definitions["api"])
    deploy(args.cluster, services, definitions)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.stderr.strip() or "AWS CLI command failed.") from error
