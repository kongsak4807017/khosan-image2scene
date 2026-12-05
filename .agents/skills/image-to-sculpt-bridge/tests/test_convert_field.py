"""Regression checks for the Image2Scene sculpt-field handoff."""

from pathlib import Path
import runpy
import tempfile
import unittest

import numpy as np

CONVERTER = Path(__file__).resolve().parents[1] / "scripts" / "convert_field.py"


def write_sphere_field(path):
    dims = (41, 51, 69)
    lo = np.array([-0.37, 1.24, -0.57])
    vox = 0.015
    center = lo + np.array([20.8, 23.7, 36.4]) * vox
    xyz = np.meshgrid(
        *[lo[i] + (np.arange(n) + 0.5) * vox for i, n in enumerate(dims)],
        indexing="ij",
        sparse=True,
    )
    radius = 0.222
    field = (np.sqrt(sum((axis - center[i]) ** 2 for i, axis in enumerate(xyz))) - radius)
    np.savez_compressed(path, F=field.astype(np.float32), lo=lo, vox=vox)
    return vox, radius


class SculptFieldBridgeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bridge = runpy.run_path(str(CONVERTER))

    def test_rectangular_field_to_closed_grounded_ply(self):
        from pipeline.mesh_dissector import load_ply_arrays

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "field.npz"
            vox, radius = write_sphere_field(source)
            receipt = self.bridge["convert_field"](source, 25.0, root / "run")
            mesh, = load_ply_arrays(root / "run" / "sculpt_webgl2.ply")

        verts = mesh.vertices
        faces = mesh.indices.reshape(-1, 3)
        lo, hi = verts.min(axis=0), verts.max(axis=0)
        np.testing.assert_allclose((lo + hi)[[0, 2]], [0, 0], atol=1e-6)
        np.testing.assert_allclose([lo[1], hi[1]], [0, 0.25], atol=1e-6)

        edges = np.sort(np.concatenate((faces[:, :2], faces[:, 1:], faces[:, [2, 0]])), axis=1)
        np.testing.assert_array_equal(np.unique(edges, axis=0, return_counts=True)[1], 2)

        center = (lo + hi) / 2
        ratios = np.linalg.norm(verts - center, axis=1) / 0.125
        self.assertLess(float(np.max(np.abs(1 - ratios))), vox / radius)
        a, b, c = (verts[faces[:, i]] - center for i in range(3))
        self.assertGreater(float(np.einsum("ij,ij->", a, np.cross(b, c))), 0)
        self.assertEqual(receipt["triangles"], len(faces))
        self.assertEqual(receipt["source_forward"], "-Y")

    def test_front_maps_to_positive_x_in_webgl2(self):
        points = np.array([[0, -2, 0], [0, 2, 0], [1, 0, 1], [-1, 0, 0]], dtype=float)
        webgl = self.bridge["to_webgl2"](points, 1.0)
        np.testing.assert_allclose(webgl, [[2, 0, 0], [-2, 0, 0], [0, 1, -1], [0, 0, 1]])

    def test_field_cut_at_boundary_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "field.npz"
            field = np.ones((3, 4, 5), dtype=np.float32)
            field[0, 1, 1] = -1.0
            np.savez(source, F=field, lo=np.zeros(3), vox=1.0)
            with self.assertRaisesRegex(ValueError, "positive .*boundary"):
                self.bridge["convert_field"](source, 25.0, Path(tmp) / "run")
            self.assertFalse((Path(tmp) / "run").exists())


if __name__ == "__main__":
    project = Path(__file__).resolve().parents[4]
    import sys

    sys.path.insert(0, str(project))
    unittest.main()
