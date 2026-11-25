"""
movie2scene — Zero-CUDA Lightweight Film Spatial Reconstruction Package.

Extracts scene-grouped multi-view clean keyframes, cross-cut camera poses,
world-grounded 3D actor blocking, 4-cue camera focus targets, and editable
Pure Procedural 3D layouts bridged directly into Image2Scene (.weave / WebGL2).
"""

from __future__ import annotations

__version__ = "1.0.0"

__all__ = [
    "__version__",
    "Movie2SceneConfig",
]

from movie2scene.config import Movie2SceneConfig
