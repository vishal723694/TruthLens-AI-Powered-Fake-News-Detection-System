from verification.verification_pipeline import VerificationPipeline


def test_verification_pipeline_returns_structured_result():
    pipeline = VerificationPipeline()
    result = pipeline.verify(
        "The official report confirmed the policy was backed by verified data and evidence.",
        url="https://www.bbc.com/news",
        evidence=[
            "The official report confirmed the policy was backed by verified data and evidence.",
            "The article includes research and official statements.",
        ],
    )

    assert result.claim_count >= 1
    assert result.verdict.verdict in {"SUPPORTED", "PARTIALLY_SUPPORTED", "REFUTED", "INSUFFICIENT_EVIDENCE"}
    assert 0.0 <= result.credibility_score <= 1.0
    assert result.evidence


def test_verification_pipeline_rejects_empty_input():
    pipeline = VerificationPipeline()

    try:
        pipeline.verify("   ")
        assert False, "Expected ValueError for empty article text"
    except ValueError:
        pass
