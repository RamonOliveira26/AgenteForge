"""Send ephemeral synthetic alerts exclusively to the local manager."""

from collections.abc import Callable


def verify_notifications(run: Callable[..., str]) -> None:
    run("up", "-d", "--wait", "alertmanager", "receiver", "prometheus", "worker")
    run("exec", "-T", "prometheus", "promtool", "check", "rules", "/etc/agentforge/rules.yaml")
    run("exec", "-T", "prometheus", "promtool", "test", "rules", "/etc/agentforge/examples.yaml")
    print(
        run(
            "exec",
            "-T",
            "api",
            "python",
            "-c",
            """
from urllib.request import Request,urlopen
from urllib.error import URLError
from datetime import datetime,UTC,timedelta
from time import monotonic,sleep
import json
from apps.worker.receiver import actions
def get(url):
    with urlopen(url,timeout=8) as r:
        return json.load(r)
def events():
    return [i for i in get("http://receiver:9412/events") if i["name"]=="QueueStalled"]
deadline=monotonic()+90
while monotonic()<deadline:
    try:
        rules=get("http://prometheus:9090/api/v1/rules")
        if len(rules["data"]["groups"][0]["rules"])==6 and not events():
            break
    except (URLError,IndexError):
        pass
    sleep(1)
else:
    raise TimeoutError("Alerts startup")
start=datetime.now(UTC)-timedelta(minutes=1)
def notify(resolved=False):
    end=datetime.now(UTC)+timedelta(seconds=-1 if resolved else 120)
    alert={"labels":{"service":"worker","alertname":"QueueStalled","severity":"critical"},
           "annotations":{"action":actions["QueueStalled"][1]},
           "startsAt":start.isoformat(),"endsAt":end.isoformat()}
    req=Request("http://alertmanager:9093/api/v2/alerts",data=json.dumps([alert]).encode(),
        headers={"Content-Type":"application/json"})
    with urlopen(req,timeout=8) as response:
        assert response.status in (200,202)
def wait_for(state):
    for i in range(40):
        if [item["state"] for item in events()]==state:
            return
        sleep(1)
    raise AssertionError("Unexpected notifications")
notify()
wait_for(["firing"])
notify()
sleep(7)
assert len(events())==1
notify(True)
wait_for(["firing","resolved"])
assert all(i["service"]=="worker" and "leases" in i["action"] for i in events())
print("Six alert rules, deduplication, action and resolution passed")
""",
        )
    )


if __name__ == "__main__":
    from check_storage import main

    main(alerts=True)
