from unittest.mock import Mock, call
from uuid import uuid4

import pytest

from apps.worker.delivery import GROUP, deliver


def test_ack_after_commit_only() -> None:
    q = Mock()
    run = uuid4()
    invoke = Mock(side_effect=[InterruptedError, False, True])
    args = (q, "stream", "1-0", {"run": str(run), "generation": "3"}, invoke)
    with pytest.raises(InterruptedError):
        deliver(*args)
    deliver(*args)
    q.xack.assert_not_called()
    deliver(*args)
    assert invoke.call_args_list == [call(run, 3)] * 3
    q.xack.assert_called_once_with("stream", GROUP, "1-0")


def test_isolate_invalid_envelope() -> None:
    q = Mock()
    invoke = Mock()
    deliver(q, "stream", "4-1", {"run": "sensitive", "generation": "2"}, invoke)
    invoke.assert_not_called()
    assert q.mock_calls == [
        call.xadd("stream:dead", {"message": "4-1", "reason": "invalid_envelope"}),
        call.xack("stream", GROUP, "4-1"),
    ]
