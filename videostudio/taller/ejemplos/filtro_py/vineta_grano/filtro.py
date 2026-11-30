import numpy as np
import cv2


def filtro(img, t, p, ctx):
    H, W = img.shape[:2]
    y, x = np.ogrid[0:H, 0:W]
    r = np.sqrt(((x - W / 2) / (W / 2)) ** 2 + ((y - H / 2) / (H / 2)) ** 2)
    v = 1.0 - float(p.get("vineta", 0.35)) * np.clip((r - 0.55) / 0.85, 0, 1) ** 2
    rng = np.random.default_rng(int(ctx.get("semilla", 0)) * 100003 + int(ctx.get("n", 0)))
    g = rng.standard_normal((H // 2, W // 2)).astype(np.float32)
    g = cv2.resize(g, (W, H), interpolation=cv2.INTER_LINEAR) * (14.0 * float(p.get("grano", 0.25)))
    out = img.astype(np.float32) * v[..., None] + g[..., None]
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)
