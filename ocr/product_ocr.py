import os, cv2, numpy as np, time, json, pathlib
from typing import List, Tuple, Dict, Any
try:
    from rapidfuzz import fuzz
    RAPIDFUZZ = True
except Exception:
    RAPIDFUZZ = False

import easyocr
try:
    import torch
    TORCH_OK = True
except Exception:
    torch = None
    TORCH_OK = False

_READER = None

def get_reader():
    global _READER
    if _READER is None:
        use_gpu = (TORCH_OK and getattr(torch, "cuda", None) and torch.cuda.is_available())
        _READER = easyocr.Reader(['ko','en'], gpu=bool(use_gpu))
    return _READER

# ---------- JSON 직렬화 안전 변환 ----------
def _json_safe(o):
    import numpy as _np
    if isinstance(o, (_np.integer,)):
        return int(o)
    if isinstance(o, (_np.floating,)):
        return float(o)
    if isinstance(o, _np.ndarray):
        return o.tolist()
    return o

def _deskew(gray):
    edges = cv2.Canny(gray, 50, 150)
    lines = cv2.HoughLines(edges, 1, np.pi/180, 120)
    if lines is None: return gray
    angles = []
    for rho, theta in lines[:,0]:
        ang = (theta*180/np.pi) - 90
        if -45 < ang < 45: angles.append(ang)
    if not angles: return gray
    m = float(np.median(angles))
    h, w = gray.shape[:2]
    M = cv2.getRotationMatrix2D((w//2, h//2), m, 1.0)
    return cv2.warpAffine(gray, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

def _binarize(gray):
    gray = cv2.GaussianBlur(gray, (3,3), 0)
    clahe = cv2.createCLAHE(2.0, (8,8))
    g2 = clahe.apply(gray)
    bw = cv2.adaptiveThreshold(g2,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY,31,7)
    bw = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, np.ones((2,2),np.uint8), 1)
    return bw

def _largest_text_roi(bw):
    cnts,_ = cv2.findContours(255-bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        h,w = bw.shape[:2]; return 0,0,w,h
    c = max(cnts, key=cv2.contourArea)
    x,y,w,h = cv2.boundingRect(c)
    pad = int(0.06*max(w,h))
    return max(0,x-pad), max(0,y-pad), min(w+2*pad, bw.shape[1]-x+pad), min(h+2*pad, bw.shape[0]-y+pad)

def preprocess_for_ocr(bgr):
    base = bgr.copy()
    gray = cv2.cvtColor(base, cv2.COLOR_BGR2GRAY)
    gray = _deskew(gray)
    bw = _binarize(gray)
    x,y,w,h = _largest_text_roi(bw)
    roi = base[y:y+h, x:x+w]
    # variant 이름 포함 (디버그 저장용)
    return [
        ("orig", roi),
        ("rot90",  cv2.rotate(roi, cv2.ROTATE_90_CLOCKWISE)),
        ("rot180", cv2.rotate(roi, cv2.ROTATE_180)),
        ("rot270", cv2.rotate(roi, cv2.ROTATE_90_COUNTERCLOCKWISE)),
        ("flip",   cv2.flip(roi, 1)),
    ]

_KR = set(range(ord('가'), ord('힣')+1))
def korean_ratio(s): return 0.0 if not s else sum(1 for ch in s if ord(ch) in _KR)/max(1,len(s))
def normalize_errors(s): return s.replace('rn','m').translate(str.maketrans({'O':'0','o':'0','I':'1','l':'1','|':'1','B':'8','S':'5','Z':'2'}))

def fuzzy(a,b):
    if not RAPIDFUZZ: return 0.0
    return fuzz.token_set_ratio(a,b)/100.0

def _draw_detections(bgr, res):
    vis = bgr.copy()
    import numpy as _np
    for it in (res or []):
        if isinstance(it, (list,tuple)) and len(it)>=3:
            box, t, c = it[:3]
        elif isinstance(it, dict):
            box, t, c = it.get('box'), it.get('text',''), it.get('conf',0)
        else:
            continue
        if box is None: continue
        box = _np.asarray(box, dtype=_np.int32)
        cv2.polylines(vis, [box], True, (0,255,0), 2)
        x = int(box[:,0].min()); y = int(box[:,1].min())
        cv2.putText(vis, f"{str(t)} ({float(c):.2f})", (x, max(0,y-4)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0,0,255), 1, cv2.LINE_AA)
    return vis

def select_best(preds, brands, products):
    best = {"text":"","score":0.0,"detail":[]}
    for txt, conf in preds:
        t = normalize_errors(txt)
        k = korean_ratio(t)
        b = max((fuzzy(t,x) for x in brands), default=0.0) if brands else 0.0
        p = max((fuzzy(t,x) for x in products), default=0.0) if products else 0.0
        score = 0.5*conf + 0.2*k + 0.2*b + 0.1*p
        best["detail"].append({"text":txt,"conf":conf,"k_ratio":k,"brand":b,"prod":p,"score":score})
        if score>best["score"]:
            best["text"], best["score"] = txt, score
    return best

def read_product_text(bgr, brand_lex=None, product_lex=None, allowlist="가-힣A-Za-z0-9+&- ", debug=None):
    """
    debug(dict)를 넘기면:
      - debug['dir']에 디버그 폴더 경로 기록
      - 각 전처리/회전 버전 오버레이 이미지를 저장하고 경로를 결과에 포함
      - 결과 dict에 'raw' / 'overlays' / 'detail' 포함
    """
    reader = get_reader()

    # 디버그 준비
    ts = time.strftime("%Y%m%d_%H%M%S")
    dbg_dir = pathlib.Path("logs/ocr") / ts
    if debug is not None:
        dbg_dir.mkdir(parents=True, exist_ok=True)
        debug["dir"] = str(dbg_dir)
        debug["variants"] = []

    preds = []
    raw_all = []
    overlays = []

    for vname, im in preprocess_for_ocr(bgr):
        res = reader.readtext(im, detail=1, paragraph=False, decoder='greedy', allowlist=allowlist)

        # 라인 정리 (JSON-safe로 캐스팅)
        lines, confs = [], []
        for it in (res or []):
            if isinstance(it,(list,tuple)) and len(it)>=3:
                box, t, c = it[:3]
            elif isinstance(it,dict):
                box, t, c = it.get('box'), it.get('text',''), it.get('conf',0)
            else:
                continue

            # box -> list[list[int,int]]
            try:
                pts = np.asarray(box).tolist() if box is not None else None
            except Exception:
                pts = box
            if pts is not None:
                box_py = [[int(float(x)), int(float(y))] for x, y in pts]
            else:
                box_py = None

            t_py = str(t) if t is not None else ""
            c_py = float(c) if c is not None else 0.0

            if t_py:
                lines.append({"text": t_py, "conf": c_py, "box": box_py})
                confs.append(c_py)

        if lines:
            preds.append((" ".join([x["text"] for x in lines]),
                          float(np.mean(confs)) if confs else 0.0))
            raw_all.append({"variant": vname, "lines": lines})

        # 오버레이 저장
        if debug is not None:
            vis = _draw_detections(im, res or [])
            out_path = str(dbg_dir / f"{vname}_overlay.jpg")
            cv2.imwrite(out_path, vis)
            overlays.append(out_path)
            debug["variants"].append({"name": vname, "overlay": out_path, "lines": lines})

    best = select_best(preds, brand_lex or [], product_lex or [])
    best["raw"] = raw_all
    best["overlays"] = overlays

    # 디버그 JSON 저장 (남은 numpy 타입도 안전 변환)
    if debug is not None:
        with open(dbg_dir / "ocr_debug.json", "w", encoding="utf-8") as f:
            json.dump({"best": best}, f, ensure_ascii=False, indent=2, default=_json_safe)

    return best

# 호환 래퍼
def process_ocr(bgr, brand_lex=None, product_lex=None, allowlist="가-힣A-Za-z0-9+&- ", debug=None):
    return read_product_text(bgr, brand_lex=brand_lex, product_lex=product_lex, allowlist=allowlist, debug=debug)
