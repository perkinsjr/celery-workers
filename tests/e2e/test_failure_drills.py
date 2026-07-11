from burbot_processing import PermanentProcessingError, TransientProcessingError, normalize


def test_documented_failure_modes_are_deterministic() -> None:
    directive = {"mode": "transient", "transient_failures": 1}
    try:
        normalize("synthetic", directive, attempt=1)
    except TransientProcessingError:
        pass
    else:
        raise AssertionError("first transient attempt must fail")
    assert normalize("synthetic", directive, attempt=2).content == "synthetic"

    try:
        normalize("synthetic", {"mode": "permanent"}, attempt=1)
    except PermanentProcessingError:
        pass
    else:
        raise AssertionError("permanent injection must fail")
