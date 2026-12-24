"""Off-the-shelf dog detector: MobileNet-SSD v2 (COCO) via OpenCV DNN."""
import os

import cv2
import numpy as np

MODEL_DIR = os.environ.get("MODEL_DIR", "/models")
DOG = 18  # COCO class id for "dog" in this model
MIN_CONFIDENCE = float(os.environ.get("DOG_MIN_CONFIDENCE", "0.5"))


class DogDetector:
    def __init__(self, model_dir: str = MODEL_DIR, min_confidence: float = MIN_CONFIDENCE):
        self.net = cv2.dnn.readNetFromTensorflow(
            os.path.join(model_dir, "frozen_inference_graph.pb"),
            os.path.join(model_dir, "graph.pbtxt"),
        )
        self.min_confidence = min_confidence

    def detect(self, img: np.ndarray) -> list[tuple[float, tuple[int, int, int, int]]]:
        """Return [(confidence, (x1, y1, x2, y2)), ...] for dogs in a grayscale or BGR frame."""
        h, w = img.shape[:2]
        bgr = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR) if img.ndim == 2 else img  # model wants 3 channels
        self.net.setInput(cv2.dnn.blobFromImage(bgr, size=(300, 300), swapRB=True))
        out = self.net.forward()  # [1, 1, N, 7]: _, class, conf, x1, y1, x2, y2
        dogs = []
        for _, cls, conf, x1, y1, x2, y2 in out[0, 0]:
            if int(cls) == DOG and conf >= self.min_confidence:
                box = (int(x1 * w), int(y1 * h), int(x2 * w), int(y2 * h))
                dogs.append((float(conf), box))
        return dogs
