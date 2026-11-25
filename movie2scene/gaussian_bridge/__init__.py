"""Experimental CPU-only Gaussian bridge for Movie2Scene.

This package does not train a Gaussian model, reconstruct a movie, or certify
the geometry/visual appearance of a captured scene.
"""
from .projection import gaussian_covariance, project_unscented, project_pinhole, project_fisheye_equidistant
from .preflight import inspect_capture, inspect_gaussian_ply, pack_capture, probe_runtime

__all__ = [
    "gaussian_covariance", "project_unscented", "project_pinhole",
    "project_fisheye_equidistant", "inspect_capture", "inspect_gaussian_ply",
    "pack_capture", "probe_runtime",
]
