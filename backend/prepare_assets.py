import pathlib
import urllib.request
import cv2
import numpy as np
import ultralytics
from ultralytics import YOLO

ASSETS_DIR = pathlib.Path(__file__).resolve().parent / "assets" / "sprites"
ASSETS_DIR.mkdir(parents=True, exist_ok=True)


def extract_with_grabcut(img_bgr: np.ndarray, box: list[int], pad: int = 4) -> np.ndarray:
    h, w = img_bgr.shape[:2]
    x1, y1, x2, y2 = [int(v) for v in box]
    x1 = max(0, x1 - pad)
    y1 = max(0, y1 - pad)
    x2 = min(w, x2 + pad)
    y2 = min(h, y2 + pad)

    crop = img_bgr[y1:y2, x1:x2]
    ch, cw = crop.shape[:2]
    mask = np.zeros((ch, cw), np.uint8)
    rect = (2, 2, max(4, cw - 4), max(4, ch - 4))
    bg_model = np.zeros((1, 65), np.float64)
    fg_model = np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(crop, mask, rect, bg_model, fg_model, 4, cv2.GC_INIT_WITH_RECT)
        fg_mask = np.where((mask == 2) | (mask == 0), 0, 255).astype(np.uint8)
        fg_mask = cv2.GaussianBlur(fg_mask, (5, 5), 0)
    except Exception:
        fg_mask = np.full((ch, cw), 255, dtype=np.uint8)

    bgra = cv2.cvtColor(crop, cv2.COLOR_BGR2BGRA)
    bgra[:, :, 3] = fg_mask
    return bgra


def main():
    model = YOLO("yolov8n.pt")
    bus_path = pathlib.Path(ultralytics.__file__).parent / "assets" / "bus.jpg"
    bus_img = cv2.imread(str(bus_path))
    assert bus_img is not None

    # Save exact crops detected by YOLOv8
    res = model.predict(bus_img, verbose=False)[0]
    persons = []
    vehicles = []
    for cls_id, conf, box in zip(res.boxes.cls, res.boxes.conf, res.boxes.xyxy):
        name = model.names[int(cls_id)]
        if name == "person" and float(conf) > 0.75:
            persons.append([int(v) for v in box])
        elif name in ("bus", "car", "truck") and float(conf) > 0.75:
            vehicles.append([int(v) for v in box])

    if len(persons) >= 1:
        cv2.imwrite(str(ASSETS_DIR / "person_intruder.png"), extract_with_grabcut(bus_img, persons[0]))
    if len(persons) >= 2:
        cv2.imwrite(str(ASSETS_DIR / "person_patrol.png"), extract_with_grabcut(bus_img, persons[1]))
    if len(vehicles) >= 1:
        cv2.imwrite(str(ASSETS_DIR / "vehicle_1.png"), extract_with_grabcut(bus_img, vehicles[0]))

    # Try fetching a clean public domain / Wikimedia backpack image for unattended object detection
    bag_urls = [
        "https://upload.wikimedia.org/wikipedia/commons/thumb/3/3e/Backpack_%28PSF%29.png/320px-Backpack_%28PSF%29.png",
        "https://images.unsplash.com/photo-1553062407-98eeb64c6a62?w=400&auto=format&fit=crop",
    ]
    bag_saved = False
    for url in bag_urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "AEGIS-Surveillance/1.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = resp.read()
            arr = np.frombuffer(data, dtype=np.uint8)
            bag_img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if bag_img is not None:
                r_bag = model.predict(bag_img, conf=0.25, verbose=False)[0]
                for cls_id, conf, box in zip(r_bag.boxes.cls, r_bag.boxes.conf, r_bag.boxes.xyxy):
                    if model.names[int(cls_id)] in ("backpack", "handbag", "suitcase"):
                        cv2.imwrite(
                            str(ASSETS_DIR / "backpack_1.png"),
                            extract_with_grabcut(bag_img, [int(v) for v in box]),
                        )
                        bag_saved = True
                        break
            if bag_saved:
                break
        except Exception as exc:
            print(f"Backpack fetch skip ({url}): {exc}")

    print("Prepared sprites:", [p.name for p in ASSETS_DIR.glob("*.png")])


if __name__ == "__main__":
    main()
