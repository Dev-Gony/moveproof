"""MoveProof — walkthrough evidence for renters.

A Flask app that compares move-in and move-out walkthrough recordings with a
vision-language model (NVIDIA Nemotron 3.5 Super VL on Nebius Token Factory),
then applies deterministic rules to classify every condition, check the
landlord's deposit deductions and draft a dispute letter.
"""
from .config import VERSION as __version__  # noqa: F401
