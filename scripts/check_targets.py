import json
import os
import subprocess
import sys

if __name__ == "__main__":
    for target in ("staging", "production"):
        cmd = [sys.executable, "scripts/af", "preflight", "--target", target]
        output = subprocess.run(
            cmd, capture_output=True, env={**os.environ, "AF_TARGETS_JSON": "{}"}, check=False
        )
        assert output.returncode == 2 and json.loads(output.stdout)["status"] == "BLOCKED"
    print("Absent staging and production denial passed")

    subprocess.run(["helm", "lint", "--strict", "deploy/bootstrap"], check=True)
    rendered = subprocess.check_output(
        ["helm", "template", "boundary", "deploy/bootstrap", "--namespace", "af-staging"], text=True
    )
    assert rendered.count("kind:") == 1 and "kind: NetworkPolicy" in rendered
    assert "namespace: af-staging" in rendered and "policyTypes: [Ingress, Egress]" in rendered
    print("Namespace and bootstrap policy passed")
