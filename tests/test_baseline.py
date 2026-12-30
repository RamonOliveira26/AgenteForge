import subprocess
import sys

import pytest
from pydantic import ValidationError

from packages.core.investigation import Diagnosis
from packages.core.runtime import Settings


def test_worker_health_imports_only_runtime() -> None:
    subprocess.run(
        [sys.executable, "-c", """
import sys
from apps.worker import main
assert 'apps.worker.investigation' not in sys.modules
assert 'packages.models.ollama' not in sys.modules
"""],
        check=True,
    )


def test_inconclusive_requires_abstention() -> None:
    with pytest.raises(ValidationError):
        Diagnosis(
            finding="insufficient_evidence",
            citations=["unsubstantiated"],
            confidence="unknown",
            limitations="unknown",
            next_action="review",
        )


def test_external_profiles_require_real_provider() -> None:
    with pytest.raises(ValidationError, match="Simulation forbidden"):
        Settings(profile="production", inference="simulation")
    with pytest.raises(ValidationError, match="reviewed digest"):
        Settings(profile="lab", inference="ollama", local_digest="")
