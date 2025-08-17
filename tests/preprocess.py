import cv2
import numpy as np
import matplotlib.pyplot as plt

# 1) Define each preprocessing pipeline

def preprocess_original(img):
    """Just grayscale."""
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

def preprocess_clahe_otsu(img):
    """CLAHE → Otsu (binary-inv)."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
    cl = clahe.apply(gray)
    _, otsu = cv2.threshold(
        cl, 0, 255,
        cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU
    )
    return otsu

def preprocess_median_otsu(img):
    """Median blur → Otsu (binary-inv)."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    med = cv2.medianBlur(gray, 3)
    _, otsu = cv2.threshold(
        med, 0, 255,
        cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU
    )
    return otsu

def preprocess_adaptive_inv(img):
    """CLAHE → adaptiveThreshold (binary-inv, block=21, C=5)."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
    cl = clahe.apply(gray)
    th = cv2.adaptiveThreshold(
        cl, 255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        blockSize=21,
        C=5
    )
    return th

def preprocess_mixed(img):
    """
    OR of Otsu and adaptive: helps catch both very light and very dark digits.
    """
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
    cl = clahe.apply(gray)

    # Otsu path
    _, o = cv2.threshold(
        cl, 0, 255,
        cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU
    )
    # adaptive path
    a = cv2.adaptiveThreshold(
        cl, 255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        blockSize=21,
        C=5
    )
    # combine
    return cv2.bitwise_or(o, a)

def preprocess_morph(img):
    """Clean with closing→opening to fill holes then remove speckles."""
    # start with our mixed result
    m = preprocess_mixed(img)
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (2,2))
    closed = cv2.morphologyEx(m, cv2.MORPH_CLOSE, k)
    opened = cv2.morphologyEx(closed, cv2.MORPH_OPEN, k)
    return opened

# 2) Load image and run all pipelines

def compare_pipelines(image_path):
    img = cv2.imread(image_path)
    if img is None:
        raise FileNotFoundError(f"Cannot load {image_path}")
    h, w = img.shape[:2]
    img = cv2.resize(
        img, (w * 12, h * 12), interpolation=cv2.INTER_CUBIC
    )

    pipelines = {
        "Original\n(gray)"        : preprocess_original,
        "CLAHE+Otsu"              : preprocess_clahe_otsu,
        "Median+Otsu"             : preprocess_median_otsu,
        "AdaptiveInv\n(b21,C5)"   : preprocess_adaptive_inv,
        "Mixed\n(Otsu ∪ Adaptive)": preprocess_mixed,
        "Morph\n(close→open)"     : preprocess_morph,
    }

    results = {name: fn(img) for name, fn in pipelines.items()}

    # 3) Visualize
    cols = 3
    rows = int(np.ceil(len(results)/cols))
    plt.figure(figsize=(cols*4, rows*3))
    for i, (name, out) in enumerate(results.items(), 1):
        ax = plt.subplot(rows, cols, i)
        ax.imshow(out, cmap="gray")
        ax.set_title(name)
        ax.axis("off")
    plt.tight_layout()
    plt.show()

from paddleocr import PaddleOCR
ocr = PaddleOCR()

if __name__ == "__main__":
    from pathlib import Path
    file_path = Path(__file__).parents[1] / "resources" / "prag_box_sample.png"
    # file_path = Path(__file__).parents[1] / "resources" / "evolution_stat.png"
    file_path = file_path.as_posix()
    compare_pipelines(file_path)  # or your path to the screenshot
