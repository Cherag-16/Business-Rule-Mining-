"""Decision detection, effective path conditions, backward slicing, and evidence construction."""

from .candidate_detector import detect_candidates
from .evidence_builder import build_evidence_package
from .models import EvidenceItemData, EvidencePackageData, ProgramSliceData, RuleCandidateData
from .path_condition import compute_effective_path_condition
from .slicer import APPROXIMATION_NOTE, compute_backward_slice

__all__ = [
    "APPROXIMATION_NOTE",
    "RuleCandidateData",
    "ProgramSliceData",
    "EvidenceItemData",
    "EvidencePackageData",
    "detect_candidates",
    "compute_effective_path_condition",
    "compute_backward_slice",
    "build_evidence_package",
]
