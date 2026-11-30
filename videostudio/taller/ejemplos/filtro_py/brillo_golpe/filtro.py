import numpy as np
import cv2


def tinte(hexa):
    return np.array([int(hexa[1:3], 16), int(hexa[3:5], 16), int(hexa[5:7], 16)], np.float32) / 255.0


def filtro(img, t, p, ctx):
    H, W = img.shape[:2]
    f = float(p.get("fuerza", 0.6)) * (0.25 + 0.75 * float(ctx.get("golpe", 0.0)))
    u = float(p.get("umbral", 0.6)) * 255.0
    chico = cv2.resize(img, (max(1, W // 4), max(1, H // 4)), interpolation=cv2.INTER_AREA).astype(np.float32)
    luz = np.clip(chico - u, 0, 255) * (255.0 / max(1.0, 255.0 - u))
    luz = cv2.GaussianBlur(luz, (0, 0), sigmaX=max(1.0, W / 160.0))
    luz = cv2.resize(luz, (W, H), interpolation=cv2.INTER_LINEAR) * tinte(p.get("color", "#FFE6A8"))
    out = img.astype(np.float32)
    out = 255.0 - (255.0 - out) * (1.0 - np.clip(luz * f / 255.0, 0, 1))
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)
