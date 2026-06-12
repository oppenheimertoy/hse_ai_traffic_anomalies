import pytest

from tap.backend.repo.experiments import ATTACK_KINDS, next_status


def test_baseline_to_attack() -> None:
    for kind in ATTACK_KINDS:
        assert next_status("baseline", kind) == "attack"


def test_attack_back_to_baseline() -> None:
    assert next_status("attack", "baseline") == "baseline"


def test_attack_to_attack() -> None:
    assert next_status("attack", "syn_flood") == "attack"


def test_done_is_terminal() -> None:
    with pytest.raises(ValueError, match="finished"):
        next_status("done", "baseline")


def test_unknown_kind() -> None:
    with pytest.raises(ValueError, match="unknown phase kind"):
        next_status("baseline", "ddos")
