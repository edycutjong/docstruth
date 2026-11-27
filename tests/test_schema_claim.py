from docstruth.schema import ClaimList


def test_model_may_omit_doc_and_write_scalar_args():
    cl = ClaimList.model_validate(
        {"claims": [{"line": 12, "quote": "q", "checker": "config_default", "args": {"key": "a.b", "expected": 6}}]}
    )
    assert cl.claims[0].doc == ""
    assert cl.claims[0].args == {"key": "a.b", "expected": "6"}
    cl = ClaimList.model_validate({"claims": [{"line": 1, "quote": "q", "args": {"x": True}}]})
    assert cl.claims[0].args == {"x": "true"}
