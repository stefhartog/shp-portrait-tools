"""The SAM 3 skin mask, the default when its add-on is installed: BiRefNet person cut-out minus Sapiens2's non-skin, with the face mesh features plus
a SAM 3 fallback for turned heads, Sapiens2's mouth, SAM 3's whole nose (in place of the nostril detector) and
SAM 3 tattoos. Ported from the skin lab (shp-skinlab,
skin_lab.py "Proposed" column), where it beat the Classic mask on lace, swimsuits, stockings and dim skin.

It returns the same parts as skin_mask.skin_mask() ({"skin", "A", "features", "colour", "rect"}), so the feature and
colour flags, feather, colour range, light range and edge protection keep applying downstream unchanged.

Needs the optional `sam3-mask` extra (PyTorch, transformers) and the three models in the
Hugging Face cache (`python -m shp_portrait_tools.fetch_models --sam3`). The app never downloads them itself:
models load with local_files_only, lazily on first use, and stay loaded (about 5 GB of GPU memory).

Licences: BiRefNet MIT; Sapiens2 and SAM 3 are Meta licences each user accepts when downloading (see MODELS.md).
"""

import importlib.util
import threading

import cv2
import numpy as np

from . import dodge_burn as D
from . import progress
from . import skin_mask as K

WORK_LONG_SIDE = 1536  # the models run on a copy this size; masks are upscaled and refined at full resolution

# BiRefNet runs code from its repository (trust_remote_code), pinned to the revision whose code was reviewed in the lab.
BIREFNET_REPO, BIREFNET_REV = "ZhengPeng7/BiRefNet", "e2bf8e4460fc8fa32bba5ea4d94b3233d367b0e4"
SAPIENS_REPO = "facebook/sapiens2-seg-0.4b"
SAM3_REPO = "facebook/sam3"
REPOS = (BIREFNET_REPO, SAPIENS_REPO, SAM3_REPO)
PACKAGES = ("torch", "transformers", "huggingface_hub", "timm", "kornia", "einops")

# Sapiens2 body-part classes (github.com/facebookresearch/sapiens2 docs/SEG.md), checked against the model at load.
SAPIENS_CLASSES = [
    "Background", "Apparel", "Eyeglass", "Face_Neck", "Hair", "Left_Foot", "Left_Hand", "Left_Lower_Arm",
    "Left_Lower_Leg", "Left_Shoe", "Left_Sock", "Left_Upper_Arm", "Left_Upper_Leg", "Lower_Clothing",
    "Right_Foot", "Right_Hand", "Right_Lower_Arm", "Right_Lower_Leg", "Right_Shoe", "Right_Sock",
    "Right_Upper_Arm", "Right_Upper_Leg", "Torso", "Upper_Clothing", "Lower_Lip", "Upper_Lip",
    "Lower_Teeth", "Upper_Teeth", "Tongue",
]
SAPIENS_SKIN = {"Face_Neck", "Left_Foot", "Left_Hand", "Left_Lower_Arm", "Left_Lower_Leg", "Left_Upper_Arm",
                "Left_Upper_Leg", "Right_Foot", "Right_Hand", "Right_Lower_Arm", "Right_Lower_Leg",
                "Right_Upper_Arm", "Right_Upper_Leg", "Torso"}
SAPIENS_MOUTH = {"Lower_Lip", "Upper_Lip", "Lower_Teeth", "Upper_Teeth", "Tongue"}
SAPIENS_NON_SKIN = {"Apparel", "Eyeglass", "Hair", "Lower_Clothing", "Upper_Clothing",
                    "Left_Shoe", "Left_Sock", "Right_Shoe", "Right_Sock"}
GATE_CONFIDENT = 0.8  # where Sapiens2's top group is less sure than this, average with MediaPipe's groups

MP_BACKGROUND, MP_HAIR, MP_BODY_SKIN, MP_FACE_SKIN, MP_CLOTHES, MP_OTHER = range(6)

SAM3_FACE_PROMPTS = ("eyes", "eyebrows", "lips")
SAM3_FACE_THRESHOLD = 0.3   # profile eyes often score 0.3-0.5; the face box limits false hits
SAM3_EYE_MAX_MM2 = 1000.0   # an eye or brow is ~150-550 mm2; bigger eyes/eyebrows hits are forehead or hair
SAM3_TATTOO_THRESHOLD = 0.5
SAM3_NOSE_THRESHOLD = 0.5   # the subject's nose scored 0.76-0.89 on all 12 lab faces, frontal and profile
SAM3_NOSE_MAX_MM2 = 4000.0  # a nose is ~1000-2000 mm2; a bigger hit is the face or the head

_MODELS = {}
_LOCK = threading.Lock()  # one image at a time through the resident models


# Availability ---------------------------------------------------------------------------------------------------

def missing_packages():
    return [name for name in PACKAGES if importlib.util.find_spec(name) is None]


def missing_models():
    """Repositories not in the local Hugging Face cache (checked without network access)."""
    from huggingface_hub import try_to_load_from_cache
    missing = []
    for repo, revision in ((BIREFNET_REPO, BIREFNET_REV), (SAPIENS_REPO, None), (SAM3_REPO, None)):
        if not isinstance(try_to_load_from_cache(repo, "config.json", revision=revision), str):
            missing.append(repo)
    return missing


def availability():
    """(available, reason) for Settings & Info. Imports nothing heavy."""
    packages = missing_packages()
    if packages:
        return False, ("SAM 3 skin mask add-on not installed (missing " + ", ".join(packages) +
                       "). Run the Tools installer again with --sam3-mask (Linux) or -Sam3Mask (Windows); see MODELS.md.")
    try:
        models = missing_models()
    except Exception as error:
        return False, f"Cannot check the SAM 3 skin mask models: {error}"
    if models:
        return False, ("SAM 3 skin mask models not downloaded: " + ", ".join(models) +
                       ". Run `python -m shp_portrait_tools.fetch_models --sam3`; see MODELS.md.")
    return True, ""


# Models (lazy, resident) ----------------------------------------------------------------------------------------

def _device():
    import torch
    return "cuda" if torch.cuda.is_available() else "cpu"


def _model(name):
    if name in _MODELS:
        return _MODELS[name]
    with progress.detail_stage(f"Load {name} model (first use)"):
        device = _device()
        if name == "BiRefNet":
            from transformers import AutoModelForImageSegmentation
            m = AutoModelForImageSegmentation.from_pretrained(
                BIREFNET_REPO, revision=BIREFNET_REV, trust_remote_code=True, local_files_only=True).to(device).eval()
            _MODELS[name] = m.half() if device == "cuda" else m
        elif name == "Sapiens2":
            from transformers import Sapiens2ForSemanticSegmentation, Sapiens2ImageProcessor
            model = Sapiens2ForSemanticSegmentation.from_pretrained(SAPIENS_REPO, local_files_only=True).to(device).eval()
            # The published config only has generic names (LABEL_0..LABEL_28): check the class count, and the
            # names themselves should a later revision ship them.
            labels = getattr(model.config, "id2label", None) or {}
            names = [labels.get(i, labels.get(str(i))) for i in range(len(labels))]
            generic = all(n == f"LABEL_{i}" for i, n in enumerate(names))
            if len(names) != len(SAPIENS_CLASSES) or not (generic or names == SAPIENS_CLASSES):
                raise ValueError("Sapiens2 classes differ from the expected 29 body-part classes")
            _MODELS[name] = (Sapiens2ImageProcessor.from_pretrained(SAPIENS_REPO, local_files_only=True), model)
        elif name == "SAM 3":
            from transformers import Sam3Model, Sam3Processor
            _MODELS[name] = (Sam3Processor.from_pretrained(SAM3_REPO, local_files_only=True),
                             Sam3Model.from_pretrained(SAM3_REPO, local_files_only=True).to(device).eval())
        else:
            raise KeyError(name)
    return _MODELS[name]


MODEL_NAMES = ("BiRefNet", "Sapiens2", "SAM 3")
PRELOAD = {"state": "idle", "error": None}  # idle, loading, ready or failed; for Settings & Info


def preload():
    """Load the resident models before the first image (Skin Tools start, or choosing SAM 3). Holds the image
    lock, so a mask asked for meanwhile waits for the models instead of loading them a second time."""
    with _LOCK:
        if all(name in _MODELS for name in MODEL_NAMES):
            PRELOAD.update(state="ready", error=None)
            return
        PRELOAD.update(state="loading", error=None)
        try:
            for name in MODEL_NAMES:
                _model(name)
        except Exception as error:
            PRELOAD.update(state="failed", error=str(error))
            raise
        PRELOAD["state"] = "ready"


# Model steps on the working copy (RGB, long side <= WORK_LONG_SIDE) ----------------------------------------------

def birefnet_person(work_rgb):
    """BiRefNet foreground probability 0..1 at working size (1024 x 1024 input, ImageNet normalisation)."""
    import torch
    m = _model("BiRefNet")
    h, w = work_rgb.shape[:2]
    x = torch.from_numpy(cv2.resize(work_rgb, (1024, 1024), interpolation=cv2.INTER_LINEAR)).float().div(255)
    x = ((x - torch.tensor([0.485, 0.456, 0.406])) / torch.tensor([0.229, 0.224, 0.225])).permute(2, 0, 1)[None]
    x = x.to(_device(), dtype=next(m.parameters()).dtype)
    with torch.no_grad():
        pred = m(x)[-1].sigmoid()[0, 0].float().cpu().numpy()
    return np.clip(cv2.resize(pred, (w, h), interpolation=cv2.INTER_LINEAR), 0, 1)


def person_rect(shape, person, margin, fallback):
    """Box around the person mask grown by margin, else the fallback box (x0, y0, x1, y1), else the whole image."""
    h, w = shape[:2]
    if person is not None and person.any():
        ys, xs = np.where(person)
        box = (xs.min(), ys.min(), xs.max(), ys.max())
    elif fallback is not None:
        box = fallback
    else:
        return [0, 0, w, h]
    return K.rect_crop(shape, box, margin)


def aspect_rect(rect, shape, aspect):
    """Grow rect to width/height = aspect, within the image where possible."""
    h, w = shape[:2]
    x0, y0, x1, y1 = rect
    cw, ch = max(1, x1 - x0), max(1, y1 - y0)
    if cw / ch < aspect:
        cw = ch * aspect
    else:
        ch = cw / aspect
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return [int(max(0, cx - cw / 2)), int(max(0, cy - ch / 2)), int(min(w, cx + cw / 2)), int(min(h, cy + ch / 2))]


def sapiens_groups(work_rgb, rect):
    """Sapiens2 probabilities summed into skin / nonskin / mouth / background, at working size, from its native
    1024 x 768 run on a 3:4 crop (rect) around the person. Outside the crop counts as background."""
    import torch
    from PIL import Image
    proc, model = _model("Sapiens2")
    x0, y0, x1, y1 = rect
    inputs = proc(images=Image.fromarray(work_rgb[y0:y1, x0:x1]), return_tensors="pt").to(_device())
    with torch.no_grad():
        logits = model(**inputs).logits
        p = torch.nn.functional.interpolate(logits, size=(y1 - y0, x1 - x0), mode="bilinear",
                                            align_corners=False).softmax(1)[0]
    idx = {n: i for i, n in enumerate(SAPIENS_CLASSES)}
    out = {}
    for group, names in (("skin", SAPIENS_SKIN), ("nonskin", SAPIENS_NON_SKIN), ("mouth", SAPIENS_MOUTH)):
        full = np.zeros(work_rgb.shape[:2], np.float32)
        full[y0:y1, x0:x1] = p[[idx[n] for n in names]].sum(0).float().cpu().numpy()
        out[group] = full
    out["background"] = np.ones(work_rgb.shape[:2], np.float32)
    out["background"][y0:y1, x0:x1] = p[idx["Background"]].float().cpu().numpy()
    return out


def mediapipe_groups(work_rgb, rect):
    """The Classic mask's MediaPipe selfie multiclass segmenter as group probabilities (letterboxed 256 x 256 run on
    rect), at working size; outside the crop counts as background."""
    h, w = work_rgb.shape[:2]
    x0, y0, x1, y1 = rect
    crop = work_rgb[y0:y1, x0:x1]
    ch, cw = crop.shape[:2]
    k = 256.0 / max(ch, cw)
    rw, rh = max(1, round(cw * k)), max(1, round(ch * k))
    inp = np.zeros((256, 256, 3), np.float32)
    oy, ox = (256 - rh) // 2, (256 - rw) // 2
    inp[oy:oy + rh, ox:ox + rw] = cv2.resize(crop, (rw, rh), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    session, name = K.seg()
    p = K.softmax(session.run(None, {name: inp[None]})[0][0])[oy:oy + rh, ox:ox + rw]
    p = np.clip(cv2.resize(p, (cw, ch), interpolation=cv2.INTER_CUBIC), 0, 1)
    out = {"skin": np.zeros((h, w), np.float32), "nonskin": np.zeros((h, w), np.float32),
           "background": np.ones((h, w), np.float32)}
    out["skin"][y0:y1, x0:x1] = p[..., MP_BODY_SKIN] + p[..., MP_FACE_SKIN]
    out["nonskin"][y0:y1, x0:x1] = p[..., MP_HAIR] + p[..., MP_CLOTHES] + p[..., MP_OTHER]
    out["background"][y0:y1, x0:x1] = p[..., MP_BACKGROUND]
    return out


def gated_nonskin(primary, secondary, confident=GATE_CONFIDENT):
    """Non-skin by argmax of (skin, nonskin, background): Sapiens2 where it is confident, else the average of both."""
    keys = ("skin", "nonskin", "background")
    pa = np.stack([primary[k] for k in keys])
    pb = np.stack([secondary[k] for k in keys])
    p = np.where((pa.max(0) < confident)[None], (pa + pb) / 2, pa)
    return p.argmax(0) == 1


def clean_small_blobs(mask, min_frac=0.0005):
    """Remove tiny specks and fill tiny holes (relative to the image area)."""
    h, w = mask.shape
    min_area = max(16, int(h * w * min_frac))
    m = mask.astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    keep = np.zeros_like(m)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] >= min_area:
            keep[lab == i] = 1
    n, lab, stats, _ = cv2.connectedComponentsWithStats((1 - keep).astype(np.uint8), connectivity=4)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] < min_area:
            keep[lab == i] = 1
    return keep.astype(bool)


class Sam3Image:
    """SAM 3 on one working image: the image is encoded once and every text prompt reuses the embeddings."""

    def __init__(self, work_rgb):
        import torch
        from PIL import Image
        self.proc, self.model = _model("SAM 3")
        inputs = self.proc(images=Image.fromarray(work_rgb), return_tensors="pt").to(_device())
        with torch.no_grad():
            self.vision = self.model.get_vision_features(pixel_values=inputs["pixel_values"])
        self.sizes = inputs["original_sizes"].tolist()

    def instances(self, prompt, threshold):
        return [m for m, _ in self.scored(prompt, threshold)]

    def scored(self, prompt, threshold):
        """[(mask, score)] for every instance of prompt above threshold, best first."""
        import torch
        text = self.proc(text=prompt, return_tensors="pt").to(_device())
        with torch.no_grad():
            outputs = self.model(vision_embeds=self.vision, input_ids=text["input_ids"],
                                 attention_mask=text["attention_mask"])
        result = self.proc.post_process_instance_segmentation(
            outputs, threshold=threshold, mask_threshold=0.5, target_sizes=self.sizes)[0]
        hits = [(m.cpu().numpy().astype(bool), float(sc)) for m, sc in zip(result["masks"], result["scores"])]
        return sorted(hits, key=lambda hit: -hit[1])


# Full-resolution helpers ----------------------------------------------------------------------------------------

def upscale(mask_work, shape):
    """A working-size mask (bool or 0..1) at full resolution, linearly interpolated (soft edges)."""
    h, w = shape[:2]
    m = mask_work.astype(np.float32)
    return m if m.shape == (h, w) else np.clip(cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR), 0, 1)


def grow_feather(mask, px_mm):
    """The standard feature treatment for a hard mask: grow 2 mm, feather 1.2 mm, x1.4 (soft 0..1)."""
    k = max(1, int(K.FEATURE_GROW_MM * px_mm)) * 2 + 1
    m = cv2.dilate((mask > 0.5).astype(np.uint8) * 255, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    return np.clip(cv2.GaussianBlur(m.astype(np.float32) / 255.0, (0, 0), max(0.8, K.FEATURE_FEATHER_MM * px_mm)) * 1.4,
                   0, 1)


def refined_A(img_u8, skin_work, backend):
    """Upscale the working-size skin mask and snap it to the full-resolution image edges (the standard refinement)."""
    h, w = img_u8.shape[:2]
    prob = upscale(skin_work, (h, w))
    ys, xs = np.where(prob > 0.02)
    full = np.zeros((h, w), np.float32)
    if len(xs) == 0:
        return full, [0, 0, w, h]
    pad = int(0.02 * max(h, w))
    rect = [max(0, xs.min() - pad), max(0, ys.min() - pad), min(w, xs.max() + 1 + pad), min(h, ys.max() + 1 + pad)]
    x0, y0, x1, y1 = rect
    full[y0:y1, x0:x1] = K._refine_crop(prob[y0:y1, x0:x1], img_u8[y0:y1, x0:x1], "SAM 3 mask", backend)
    return full, rect


def face_scale(face):
    """A turned face's eye distance in px from its YuNet row: never under 35% of the box (YuNet's eye distance
    shrinks with head turn)."""
    f = np.asarray(face, np.float64)
    return max(float(np.linalg.norm(f[6:8] - f[4:6])), 0.35 * max(f[2], f[3]))


def sam3_face_features(sam, face, k, work_shape, full_shape):
    """SAM 3's eyes, eyebrows and lips inside a square 1.6x the YuNet box, full resolution, grown and feathered.
    k = working / full scale."""
    S_face = face_scale(face)
    f = np.asarray(face, np.float64)
    cx, cy, half = (f[0] + f[2] / 2) * k, (f[1] + f[3] / 2) * k, 0.8 * max(f[2], f[3]) * k
    hw, ww = work_shape[:2]
    x0, y0 = max(0, int(cx - half)), max(0, int(cy - half))
    x1, y1 = min(ww, int(cx + half)), min(hw, int(cy + half))
    max_px = SAM3_EYE_MAX_MM2 * (S_face * k / D.IPD_MM) ** 2
    hits = np.zeros((hw, ww), bool)
    for prompt in SAM3_FACE_PROMPTS:
        for m in sam.instances(prompt, SAM3_FACE_THRESHOLD):
            part = m[y0:y1, x0:x1]
            if part.any() and (prompt == "lips" or part.sum() <= max_px):
                hits[y0:y1, x0:x1] |= part
    if not hits.any():
        return None
    return grow_feather(upscale(hits, full_shape), S_face / D.IPD_MM)


def face_crop(face, face_info, shape):
    """A square around the subject's face (1.6x the YuNet box, else 1.3x the face mesh's extent), clipped to the
    image, as (x0, y0, x1, y1, px_per_mm or None for the mesh), or None without either."""
    h, w = shape[:2]
    if face is not None:
        f = np.asarray(face, np.float64)
        cx, cy, half = f[0] + f[2] / 2, f[1] + f[3] / 2, 0.8 * max(f[2], f[3])
        px_mm = face_scale(face) / D.IPD_MM
    elif face_info is not None and not face_info[2] < 0.5:
        p = np.asarray(face_info[0])[:, :2]
        (x0, y0), (x1, y1) = p.min(0), p.max(0)
        cx, cy, half = (x0 + x1) / 2, (y0 + y1) / 2, 0.65 * max(x1 - x0, y1 - y0)
        px_mm = None  # the caller's subject scale
    else:
        return None
    x0, y0, x1, y1 = max(0, int(cx - half)), max(0, int(cy - half)), min(w, int(cx + half)), min(h, int(cy + half))
    if x1 - x0 < 16 or y1 - y0 < 16:
        return None
    return x0, y0, x1, y1, px_mm


def sam3_nose(img_u8, face, face_info, S):
    """The subject's whole nose from SAM 3 on a full-resolution crop of the face (nostrils are too small to find on
    the working copy), grown and feathered like the other features; None when SAM 3 finds no plausible nose."""
    crop = face_crop(face, face_info, img_u8.shape)
    if crop is None:
        return None
    x0, y0, x1, y1, px_mm = crop
    px_mm = px_mm or S / D.IPD_MM
    sam = Sam3Image(cv2.cvtColor(img_u8[y0:y1, x0:x1], cv2.COLOR_BGR2RGB))
    for m, _ in sam.scored("nose", SAM3_NOSE_THRESHOLD):
        if m.sum() <= SAM3_NOSE_MAX_MM2 * px_mm ** 2:  # the best plausible one: one subject, one nose
            out = np.zeros(img_u8.shape[:2], bool)
            out[y0:y1, x0:x1] = m
            return grow_feather(out.astype(np.float32), S / D.IPD_MM)
    return None


# The mask -------------------------------------------------------------------------------------------------------

def skin_mask(img_u8, face_info, face, box, S, use_features=True, use_colour=True, colour_lo=3.5, colour_hi=6.0,
              use_nostrils=True, *, backend="cpu"):
    """The SAM 3 mask's parts for the BGR image img_u8, in the same form as skin_mask.skin_mask().
    face_info is the face mesh (as there); face is the subject's YuNet row (full-resolution px) or None; box the
    person box; S the subject scale."""
    with _LOCK:
        return _skin_mask(img_u8, face_info, face, box, S, use_features, use_colour, colour_lo, colour_hi,
                          use_nostrils, backend)


def _skin_mask(img_u8, face_info, face, box, S, use_features, use_colour, colour_lo, colour_hi, use_nostrils, backend):
    h, w = img_u8.shape[:2]
    k = min(1.0, WORK_LONG_SIDE / max(h, w))
    with progress.detail_stage("SAM 3 mask: working copy"):
        rgb = cv2.cvtColor(img_u8, cv2.COLOR_BGR2RGB)
        work = cv2.resize(rgb, (round(w * k), round(h * k)), interpolation=cv2.INTER_AREA) if k < 1 else rgb
    with progress.detail_stage("SAM 3 mask: person cut-out (BiRefNet)"):
        person = birefnet_person(work) > 0.5
    fallback_box = None if box is None else tuple(v * k for v in box)
    with progress.detail_stage("SAM 3 mask: body parts (Sapiens2)"):
        sapiens_rect = aspect_rect(person_rect(work.shape, person, 1.1, fallback_box), work.shape, 768 / 1024)
        sap = sapiens_groups(work, sapiens_rect)
    with progress.detail_stage("SAM 3 mask: second opinion where unsure (MediaPipe)"):
        mp = mediapipe_groups(work, person_rect(work.shape, person, 1.15, fallback_box))
        nonskin = gated_nonskin(sap, mp)
    with progress.detail_stage("SAM 3 mask: person minus non-skin, clean-up"):
        skin_work = clean_small_blobs(person & ~nonskin)
    A, rect = refined_A(img_u8, skin_work, backend)

    face_detected = face_info is not None and not face_info[2] < 0.5
    feats = np.zeros((h, w), np.float32)
    if use_features and face_detected:
        with progress.detail_stage("Facial feature mask"):
            feats = K.feature_mask(img_u8.shape, face_info, S)
    if use_nostrils:
        with progress.detail_stage("SAM 3 mask: nose (SAM 3)"):
            nose = sam3_nose(img_u8, face, face_info, S)
        if nose is not None:
            feats = np.maximum(feats, nose)
        elif face_detected:
            with progress.detail_stage("Nostril detection and mask"):
                feats = np.maximum(feats, K.nostril_mask(img_u8, face_info, S))
    with progress.detail_stage("SAM 3 mask: encode image (SAM 3)"):
        sam = Sam3Image(work)
    if use_features and not face_detected and face is not None:
        with progress.detail_stage("SAM 3 mask: turned-head features (SAM 3)"):
            turned = sam3_face_features(sam, face, k, work.shape, (h, w))
            if turned is not None:
                feats = np.maximum(feats, turned)
    if use_features:
        with progress.detail_stage("SAM 3 mask: mouth (Sapiens2)"):
            mouth = sap["mouth"] > 0.5
            if mouth.any():
                feats = np.maximum(feats, grow_feather(upscale(mouth, (h, w)), S / D.IPD_MM))
    with progress.detail_stage("SAM 3 mask: tattoos (SAM 3)"):
        tattoo = np.zeros(work.shape[:2], bool)
        for m in sam.instances("tattoo", SAM3_TATTOO_THRESHOLD):
            tattoo |= m
        if tattoo.any():
            feats = np.maximum(feats, upscale(tattoo, (h, w)))
    keep = K.colour_keep(img_u8, A, feats, S, colour_lo, colour_hi) if use_colour else np.ones_like(A)
    with progress.detail_stage("Combine source mask components"):
        skin = np.clip(A * (1 - feats) * keep, 0, 1).astype(np.float32)
    return {"skin": skin, "A": A, "features": feats.astype(np.float32), "colour": keep, "rect": rect}
