import json
from os import environ
from time import time


def metric(name, value=1, unit="Count", **details):
    environment = environ.get("NEUROADAPT_ENVIRONMENT")
    if environment:
        print(json.dumps({
            "_aws": {
                "Timestamp": int(time() * 1000),
                "CloudWatchMetrics": [{
                    "Namespace": "NeuroAdapt",
                    "Dimensions": [["Environment"]],
                    "Metrics": [{"Name": name, "Unit": unit}],
                }],
            },
            "Environment": environment, name: value, **details,
        }), flush=True)


def model_usage(operation, response):
    usage = response.get("usage")
    if isinstance(usage, dict):
        for field, name in (("prompt_tokens", "ModelInputTokens"), ("completion_tokens", "ModelOutputTokens")):
            count = usage.get(field)
            if type(count) is int and count >= 0:
                metric(name, count, operation=operation)


if __name__ == "__main__":
    from neuroadapt.worker import job_queue

    queue = job_queue()
    metric("QueueDepth", queue.count)
