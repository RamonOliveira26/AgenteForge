"""Verify provisioning and evaluation through an authenticated Grafana data source."""

import base64
import json
from collections.abc import Callable
from time import monotonic, sleep
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def verify_boards(
    base: str, cookie: str, get: Callable[[str], Any], run: Callable[..., str], password: str
) -> None:
    run("up", "-d", "--wait", "prometheus", "grafana")
    url = "http://" + run("port", "grafana", "3000")
    headers = {
        "Authorization": "Basic " + base64.b64encode(("operator:" + password).encode()).decode()
    }

    def api(route: str, private: bool = True) -> Any:
        request = Request(url + "/api/" + route, headers=headers if private else {})
        with urlopen(request, timeout=10) as reply:
            return json.load(reply)

    until = monotonic() + 180
    while monotonic() < until:
        try:
            if api("health")["database"] == "ok" and len(api("search?tag=agentforge")) == 4:
                break
        except (URLError, ConnectionError, TimeoutError):
            pass
        sleep(2)
    else:
        raise TimeoutError("Grafana provisioning")
    try:
        api("dashboards/uid/af-queue", False)
    except HTTPError as error:
        assert error.code in {401, 403}
    else:
        raise AssertionError("Unprotected dashboard")

    # Keep worker off until admission to create a measured backlog.
    workflow = get("/api/v1/lab")["workflow_version_id"]
    data = json.dumps(
        {"strategy": "single", "incident_id": "INC-002", "workflow_version_id": workflow}
    ).encode()
    req = Request(
        base + "/api/v1/runs",
        data=data,
        headers={
            "Content-Type": "application/json",
            "Cookie": cookie,
            "Origin": "http://127.0.0.1:5173",
            "Idempotency-Key": "incident",
            "X-CSRF-Token": get("/api/v1/csrf")["token"],
        },
    )
    with urlopen(req, timeout=30) as response:
        rid = json.load(response)["id"]
    assert get("/api/v1/runs/" + rid)["state"] == "queued"
    sleep(6)
    run("up", "-d", "--wait", "worker", "readers", "tickets")
    until = monotonic() + 90
    while get("/api/v1/runs/" + rid)["state"] != "succeeded":
        if monotonic() > until:
            raise TimeoutError("Dashboard investigation")
        sleep(1)

    def query(expression: str) -> list[dict[str, Any]]:
        route = "datasources/proxy/uid/af-series/api/v1/query?" + urlencode(
            {"query": expression.replace("$environment", "lab")}
        )
        result = api(route)
        assert result["status"] == "success" and rid not in json.dumps(result)
        return list(result["data"]["result"])

    until = monotonic() + 60
    while monotonic() < until:
        samples = query('sum(af_abstentions_total{environment="lab"})')
        if samples and float(samples[0]["value"][1]) == 1:
            break
        sleep(2)
    else:
        raise AssertionError("Missing expected abstention")
    for name in ("service", "queue", "providers", "quality"):
        board = api("dashboards/uid/af-" + name)["dashboard"]
        assert board["links"][0]["keepTime"] and board["links"][0]["includeVars"]
        assert rid not in json.dumps(board) and "tenant_id" not in json.dumps(board)
        assert len(board["panels"]) == 6
        for panel in board["panels"]:
            expr = panel["targets"][0]["expr"]
            samples = query(expr)
            if panel["title"] in ("New runs", "Attempts", "Abstentions"):
                assert len(samples) == 1 and float(samples[0]["value"][1]) == 1
            if panel["title"] == "Measured spend":
                assert not samples
    print("Four protected dashboards, 24 queries, injected incident and missing price passed")


if __name__ == "__main__":
    from check_storage import main

    main(boards=True)
