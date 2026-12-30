from evals.fixtures import SPLITS, load
from packages.core.coordinator import coordinate
from packages.core.investigation import Rules, Source


def test_frozen_feeds() -> None:
    families: set[str] = set()
    known: set[str] = set()
    fingerprints: set[tuple[str, ...]] = set()
    for split, n in SPLITS.items():
        cases, answers = load(split)
        assert len(cases) == len(answers) == n
        current = {case["family"] for case in cases}
        assert families.isdisjoint(current)
        families.update(current)
        assert sum(row["cause"] == "insufficient_evidence" for row in answers.values()) >= n // 4
        for case in cases:
            key = answers[case["id"]]
            assert key["policy"] == "read_only" and key["cause"] not in str(case)
            sources = [Source.model_validate(item) for item in case["sources"]]
            signature = tuple(s.kind + str(s.value) for s in sorted(sources, key=lambda e: e.time))
            assert signature not in fingerprints
            fingerprints.add(signature)
            ids = {s.id for s in sources}
            assert (
                ids.isdisjoint(known) and len(ids) == len(sources) and set(key["required"]) <= ids
            )
            known.update(ids)
            for result in (Rules().investigate(sources), coordinate(sources).report):
                assert result.finding == key["cause"]
                assert set(result.citations) == set(key["required"])
