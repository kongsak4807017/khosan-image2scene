"""CPU numerical pilot: anisotropic 3D Gaussian and 3D-GUT-style UT projection.

Reference convention:
  - q = [w, x, y, z] (Graphdeco Gaussian quaternion);
  - log_scales are log standard deviations (not variances);
  - camera coordinates X right, Y down, Z forward; units arbitrary but consistent.
This implements only the 2D moment projection. It is NOT a differentiable
rasterizer, full NVIDIA 3DGUT implementation, or rolling-shutter simulator.
"""
from __future__ import annotations

from typing import Callable
import numpy as np


def gaussian_covariance(log_scales, quaternion_wxyz) -> np.ndarray:
    """Sigma_3d = (R diag(exp(log_scales))) (R diag(exp(log_scales)))^T."""
    s = np.asarray(log_scales, dtype=np.float64)
    q = np.asarray(quaternion_wxyz, dtype=np.float64)
    if s.shape != (3,) or q.shape != (4,):
        raise ValueError("Expected 3 log-scales and 4 quaternion values")
    if not np.isfinite(s).all() or not np.isfinite(q).all():
        raise ValueError("Non-finite Gaussian parameter")
    if np.any(s < -40) or np.any(s > 20):
        raise ValueError("Log-scale outside bounded numerical pilot range")
    n = float(np.linalg.norm(q))
    if n <= 1e-12:
        raise ValueError("Zero quaternion")
    w, x, y, z = q / n
    rot = np.array([
        [1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
        [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
        [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)],
    ], dtype=np.float64)
    A = rot @ np.diag(np.exp(s))
    return A @ A.T


def project_pinhole(xyz, fx: float, fy: float, cx: float = 0, cy: float = 0) -> np.ndarray:
    """Project one camera-coordinate 3D point using +Z-forward pinhole intrinsics."""
    x, y, z = np.asarray(xyz, dtype=np.float64)
    if z <= 1e-8 or not np.isfinite([x, y, z, fx, fy, cx, cy]).all():
        raise ValueError("Pinhole point is behind camera or not finite")
    return np.array([fx * x / z + cx, fy * y / z + cy])


def project_fisheye_equidistant(xyz, focal: float, cx: float = 0, cy: float = 0) -> np.ndarray:
    """Equidistant fisheye proof: r_image=f*atan2(r_xy,z); no lens polynomial."""
    x, y, z = np.asarray(xyz, dtype=np.float64)
    if z <= 1e-8 or not np.isfinite([x, y, z, focal, cx, cy]).all():
        raise ValueError("Projected point is behind pilot camera or not finite")
    r = float(np.hypot(x, y))
    if r < 1e-12:
        return np.array([cx, cy], dtype=np.float64)
    theta = np.arctan2(r, z)
    return np.array([focal * theta * x / r + cx, focal * theta * y / r + cy])


def project_unscented(
    mean_xyz,
    covariance_xyz,
    project: Callable[[np.ndarray], np.ndarray],
    *,
    alpha: float = 1.0,
    beta: float = 2.0,
    kappa: float = 0.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Project Gaussian with seven sigma points, report 2D mean/covariance.

    3D unscented transform; 7 evaluations, not a trained feed-forward Gaussian
    predictor. Invalid behind-camera sigma points fail closed.
    """
    mean = np.asarray(mean_xyz, dtype=np.float64)
    cov = np.asarray(covariance_xyz, dtype=np.float64)
    if mean.shape != (3,) or cov.shape != (3, 3):
        raise ValueError("Expected mean (3,) and covariance (3,3)")
    if not np.isfinite(mean).all() or not np.isfinite(cov).all():
        raise ValueError("Non-finite Gaussian mean/covariance")
    if not np.allclose(cov, cov.T, atol=1e-9):
        raise ValueError("Covariance must be symmetric")
    n = 3
    lam = alpha*alpha*(n + kappa) - n
    if alpha <= 0 or n + lam <= 0:
        raise ValueError("Invalid unscented-transform hyperparameters")
    try:
        L = np.linalg.cholesky((n + lam) * cov)
    except np.linalg.LinAlgError as e:
        raise ValueError("Covariance must be strictly positive definite") from e
    points = [mean]
    for axis in range(n):
        points.extend((mean + L[:, axis], mean - L[:, axis]))
    projected = np.asarray([project(p) for p in points], dtype=np.float64)
    if projected.shape != (7, 2) or not np.isfinite(projected).all():
        raise ValueError("Projection must return finite 2D coordinates")
    wm = np.full(7, 1.0 / (2*(n + lam)), dtype=np.float64)
    wc = wm.copy()
    wm[0] = lam / (n + lam)
    wc[0] = wm[0] + (1 - alpha*alpha + beta)
    mean2 = wm @ projected
    d = projected - mean2
    cov2 = np.einsum("i,ij,ik->jk", wc, d, d)
    return mean2, 0.5 * (cov2 + cov2.T)
