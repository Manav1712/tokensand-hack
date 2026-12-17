from skill_warden.static.rules import bundled_configs, rules_sha256


def test_bundled_configs_include_memory_and_liveness() -> None:
    names = [path.name for path in bundled_configs()]

    assert "memory.yaml" in names
    assert "liveness.yaml" in names
    assert names == sorted(names)


def test_rules_sha256_is_stable() -> None:
    assert rules_sha256() == rules_sha256()
    assert len(rules_sha256()) == 64
