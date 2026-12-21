import unittest
from lora_autograd import LoRALinear

class TestStage01LoRAAutograd(unittest.TestCase):
    def test_zero_b_identity_and_finite_diff_jacobian(self) -> None:
        w0 = [[0.5, -0.2, 0.1, 0.3], [0.1, 0.4, -0.3, 0.2], [-0.4, 0.1, 0.6, -0.1]]
        a = [[0.2, -0.1, 0.3, 0.4], [-0.3, 0.5, 0.1, -0.2]]
        b_zero = [[0.0, 0.0], [0.0, 0.0], [0.0, 0.0]]
        layer0 = LoRALinear(w0, a, b_zero, alpha=4.0)
        x = [1.0, -0.5, 0.8, 0.2]
        y0 = layer0.forward(x)
        for i in range(3):
            self.assertAlmostEqual(y0[i], sum(w0[i][j] * x[j] for j in range(4)), places=12)

        b = [[0.3, -0.2], [-0.1, 0.4], [0.2, 0.5]]
        layer = LoRALinear(w0, a, b, alpha=4.0)
        gy = [0.7, -0.4, 0.9]
        grads = layer.backward(x, gy)
        self.assertIsNone(grads["grad_w0"])
        eps = 1e-6
        a_p = [row[:] for row in a]; a_p[0][1] += eps
        a_m = [row[:] for row in a]; a_m[0][1] -= eps
        lp = sum(LoRALinear(w0, a_p, b, 4.0).forward(x)[k] * gy[k] for k in range(3))
        lm = sum(LoRALinear(w0, a_m, b, 4.0).forward(x)[k] * gy[k] for k in range(3))
        self.assertAlmostEqual(grads["grad_a"][0][1], (lp - lm) / (2 * eps), places=6)

if __name__ == "__main__":
    unittest.main()
