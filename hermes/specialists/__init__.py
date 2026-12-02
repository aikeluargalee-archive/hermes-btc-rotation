"""Deterministic Specialist Profile processors (S1-S5) producing Section 8 JSON packets."""

from hermes.specialists.s1_micro_flow import S1MicroFlowSpecialist
from hermes.specialists.s2_structure_regime import S2StructureRegimeSpecialist
from hermes.specialists.s3_derivatives import S3DerivativesSpecialist
from hermes.specialists.s4_onchain_flow import S4OnChainFlowSpecialist
from hermes.specialists.s5_macro_catalyst import S5MacroCatalystSpecialist

__all__ = [
    "S1MicroFlowSpecialist",
    "S2StructureRegimeSpecialist",
    "S3DerivativesSpecialist",
    "S4OnChainFlowSpecialist",
    "S5MacroCatalystSpecialist",
]
