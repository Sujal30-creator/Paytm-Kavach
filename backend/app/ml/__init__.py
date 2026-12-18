"""ML models for deterministic scam and manipulation detection.

The classifier is trained once at import time (or loaded from a versioned artifact) and runs
synchronously on the normalised text. It never contacts a network and never makes payment
decisions. Its output is evidence for the user to act on, not an authoritative verdict.
"""
