"""Verification subsystem for TruthLens fact checking and claim evaluation."""

from .claim_extractor import Claim, ClaimExtractor
from .claim_normalizer import ClaimNormalizer, NormalizedClaim
from .evidence_matcher import EvidenceCandidate, EvidenceMatcher
from .verdict_engine import Verdict, VerdictEngine
from .verification_pipeline import VerificationPipeline, VerificationResult

__all__ = [
    "Claim",
    "ClaimExtractor",
    "ClaimNormalizer",
    "NormalizedClaim",
    "EvidenceCandidate",
    "EvidenceMatcher",
    "Verdict",
    "VerdictEngine",
    "VerificationPipeline",
    "VerificationResult",
]
