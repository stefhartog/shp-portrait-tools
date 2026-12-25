"""The SAM 3 skin mask: its non-model steps, the orchestration with stubbed models, and the fallback to the
Classic mask. The models themselves are exercised by hand in the sam3-mask environment (see MODELS.md)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from shp_portrait_tools.modules.skin import sam3_mask as P
from shp_portrait_tools.modules.skin import ui_server as U


class StepTests(unittest.TestCase):
    def test_gated_nonskin_trusts_confident_sapiens_and_averages_where_unsure(self):
        ones = np.ones((1, 3), np.float32)
        sapiens = {"skin": ones * [[0.9, 0.5, 0.2]], "nonskin": ones * [[0.05, 0.45, 0.7]],
                   "background": ones * [[0.05, 0.05, 0.1]]}
        mediapipe = {"skin": ones * [[0.0, 0.1, 0.9]], "nonskin": ones * [[1.0, 0.9, 0.05]],
                     "background": ones * [[0.0, 0.0, 0.05]]}
        # pixel 0: Sapiens2 sure of skin (MediaPipe ignored); 1: unsure, average says non-skin;
        # 2: unsure (0.7), average says skin.
        self.assertEqual(P.gated_nonskin(sapiens, mediapipe).tolist(), [[False, True, False]])

    def test_clean_small_blobs_drops_specks_and_fills_pinholes(self):
        m = np.zeros((200, 200), bool)
        m[20:180, 20:180] = True
        m[100, 100] = False          # pinhole
        m[5, 5] = True               # speck
        out = P.clean_small_blobs(m)
        self.assertTrue(out[100, 100])
        self.assertFalse(out[5, 5])
        self.assertTrue(out[20:180, 20:180].all())

    def test_aspect_rect_and_person_rect(self):
        x0, y0, x1, y1 = P.aspect_rect([100, 100, 200, 400], (1000, 1000), 0.75)
        self.assertAlmostEqual((x1 - x0) / (y1 - y0), 0.75, places=2)
        self.assertEqual(P.aspect_rect([0, 0, 10, 10], (20, 30), 0.75)[:2], [0, 0])
        person = np.zeros((100, 100), bool)
        person[40:60, 30:50] = True
        self.assertEqual(P.person_rect((100, 100), person, 1.0, None), [30, 40, 49, 59])
        self.assertEqual(P.person_rect((100, 100), None, 1.0, (10, 10, 20, 20)), [10, 10, 20, 20])
        self.assertEqual(P.person_rect((100, 100), None, 1.0, None), [0, 0, 100, 100])

    def test_face_scale_never_under_35_percent_of_the_box(self):
        face = np.zeros(15)
        face[:4] = (0, 0, 100, 120)
        face[4:8] = (40, 50, 50, 50)  # a 10 px eye distance (turned head)
        self.assertAlmostEqual(P.face_scale(face), 42.0)
        face[6] = 100
        self.assertAlmostEqual(P.face_scale(face), 60.0)

    def test_availability_reports_missing_packages_and_models(self):
        with patch.object(P.importlib.util, "find_spec", return_value=None):
            ok, reason = P.availability()
        self.assertFalse(ok)
        self.assertIn("not installed", reason)
        with patch.object(P, "missing_packages", return_value=[]), \
                patch.object(P, "missing_models", return_value=[P.SAM3_REPO]):
            ok, reason = P.availability()
        self.assertFalse(ok)
        self.assertIn("facebook/sam3", reason)
        self.assertIn("--sam3", reason)


class PipelineTests(unittest.TestCase):
    """_skin_mask with the three models replaced by fixed outputs on a synthetic image."""

    def run_pipeline(self, *, face_info=None, face=None, tattoo=True, nose="small"):
        h, w = 400, 300
        img = np.full((h, w, 3), (120, 150, 200), np.uint8)
        img[:, :40] = (40, 40, 40)                       # background strip
        person = np.zeros((h, w), np.float32)
        person[20:390, 60:260] = 1
        groups = {k: np.zeros((h, w), np.float32) for k in ("skin", "nonskin", "mouth", "background")}
        groups["skin"][:] = 0.9
        groups["nonskin"][300:390, 60:260] = 0.95          # shorts
        groups["skin"][300:390, 60:260] = 0.03
        groups["mouth"][80:90, 150:170] = 0.9
        mp = {k: groups[k].copy() for k in ("skin", "nonskin", "background")}

        class Sam:
            def __init__(self, rgb):
                self.shape = rgb.shape[:2]   # the working copy, or the face crop for the nose

            def instances(self, prompt, threshold):
                return [m for m, _ in self.scored(prompt, threshold)]

            def scored(self, prompt, threshold):
                m = np.zeros(self.shape, bool)
                if prompt == "tattoo" and tattoo:
                    m[150:200, 200:240] = True
                if prompt == "eyes":
                    m[60:66, 130:140] = True
                if prompt == "nose" and nose == "small":
                    m[50:70, 48:64] = True       # crop of the test face (84..196, 19..131): full y 69..89, x 132..148
                if prompt == "nose" and nose == "huge":
                    m[:] = True                  # the whole face: not a nose
                return [(m, 0.8)] if m.any() else []

        refine = lambda prob, crop, attempt, backend: prob
        with patch.object(P, "birefnet_person", return_value=person), \
                patch.object(P, "sapiens_groups", return_value=groups), \
                patch.object(P, "mediapipe_groups", return_value=mp), \
                patch.object(P, "Sam3Image", Sam), \
                patch.object(P.K, "_refine_crop", side_effect=refine):
            return P.skin_mask(img, face_info, face, (60, 20, 260, 390), 60.0)

    def test_parts_match_the_standard_shape_and_exclude_clothing_mouth_and_tattoos(self):
        res = self.run_pipeline()
        self.assertEqual(set(res) - {"rect"}, {"skin", "A", "features", "colour"})
        for key in ("skin", "A", "features", "colour"):
            self.assertEqual(res[key].shape, (400, 300))
            self.assertEqual(res[key].dtype, np.float32)
        self.assertGreater(res["A"][200, 100], 0.5)      # bare skin
        self.assertLess(res["A"][350, 150], 0.5)         # shorts: Sapiens2 non-skin
        self.assertLess(res["A"][200, 20], 0.5)          # background
        self.assertGreater(res["features"][175, 220], 0.5)  # tattoo
        self.assertGreater(res["features"][85, 160], 0.5)   # Sapiens2 mouth
        self.assertLess(res["skin"][175, 220], 0.5)

    def test_turned_head_uses_sam3_face_features_only_when_the_mesh_rejects_the_face(self):
        face = np.zeros(15)
        face[:4] = (110, 40, 60, 70)
        face[4:8] = (125, 63, 145, 63)
        rejected = self.run_pipeline(face_info=None, face=face, tattoo=False)
        self.assertGreater(rejected["features"][63, 135], 0.5)
        no_face = self.run_pipeline(face_info=None, face=None, tattoo=False)
        self.assertLess(no_face["features"][63, 135], 0.5)

    def test_whole_nose_from_sam3_on_the_face_crop_and_implausible_hits_ignored(self):
        face = np.zeros(15)
        face[:4] = (110, 40, 60, 70)
        face[4:8] = (125, 63, 145, 63)
        res = self.run_pipeline(face=face, tattoo=False)
        self.assertGreater(res["features"][75, 140], 0.5)
        self.assertLess(res["skin"][75, 140], 0.5)
        self.assertLess(res["features"][250, 140], 0.5)
        huge = self.run_pipeline(face=face, tattoo=False, nose="huge")
        self.assertLess(huge["features"][75, 140], 0.5)
        self.assertLess(huge["features"][120, 100], 0.5)
        self.assertIsNone(P.face_crop(None, None, (400, 300)))


class FallbackAndSettingTests(unittest.TestCase):
    def setUp(self):
        self.t = {"face_info": None, "face": None, "kp": None, "sc": None}
        self.standard = {"skin": "std"}

    def generate(self, method, available=(True, ""), sam3=None, error=None):
        def sam3_call(*args, **kwargs):
            if error:
                raise error
            return sam3

        with patch.object(U.M, "person_box", return_value=(0, 0, 10, 10)), \
                patch.object(U.K, "skin_mask", return_value=self.standard), \
                patch.object(P, "availability", return_value=available), \
                patch.object(P, "skin_mask", side_effect=sam3_call), \
                patch("builtins.print"):
            return U.generate_skin_mask(np.zeros((10, 10, 3), np.uint8), self.t, 50.0, method)

    def test_sam3_falls_back_to_classic_with_a_note(self):
        self.assertEqual(self.generate("classic"), (self.standard, "classic", None))
        self.assertEqual(self.generate("sam3", sam3={"skin": "pro"}), ({"skin": "pro"}, "sam3", None))
        res, used, note = self.generate("sam3", available=(False, "add-on missing"))
        self.assertEqual((res, used), (self.standard, "classic"))
        self.assertIn("add-on missing", note)
        res, used, note = self.generate("sam3", error=RuntimeError("CUDA out of memory"))
        self.assertEqual((res, used), (self.standard, "classic"))
        self.assertIn("CUDA out of memory", note)

    def test_method_setting_is_validated_stored_and_defaults_to_sam3(self):
        self.assertEqual(U.mask_method_setting({}), "sam3")
        for saved, current in (("sam3", "sam3"), ("classic", "classic"), ("proposed", "sam3"), ("standard", "classic")):
            self.assertEqual(U.mask_method_setting({"skin_mask_method": saved}), current)
        with patch.object(P, "missing_packages", return_value=["torch"]):  # quiet unless SAM 3 was asked for
            self.assertEqual(U.active_mask_method({}), "classic")
            self.assertEqual(U.active_mask_method({"skin_mask_method": "sam3"}), "sam3")
        with patch.object(P, "missing_packages", return_value=[]):
            self.assertEqual(U.active_mask_method({}), "sam3")
            self.assertEqual(U.active_mask_method({"skin_mask_method": "classic"}), "classic")
        with self.assertRaises(ValueError):
            U.mask_method_setting({"skin_mask_method": "magic"})
        with tempfile.TemporaryDirectory() as folder:
            settings = Path(folder) / "settings.json"
            settings.write_text(json.dumps({"layer_transfer": {"format": "png", "exclude_opaque_alpha": True},
                                            "mask_placement": "folder"}))
            with patch.object(U, "GLOBAL_SETTINGS", settings), patch.object(U, "PRESETS", Path(folder) / "p.json"), \
                    patch.object(U, "preload_sam3_mask") as preload:
                saved = U.api_global_settings({"skin_mask_method": "sam3"})
                preload.assert_called_once_with("sam3")
                self.assertEqual(saved["skin_mask_method"], "sam3")
                self.assertEqual(json.loads(settings.read_text())["skin_mask_method"], "sam3")
                settings.write_text(json.dumps({**json.loads(settings.read_text()), "skin_mask_method": "proposed"}))
                self.assertEqual(U.read_global_settings()["skin_mask_method"], "sam3")
                with self.assertRaises(ValueError):
                    U.api_global_settings({"skin_mask_method": "magic"})

    def test_models_preload_once_under_the_image_lock(self):
        loaded = []

        def load(name):
            self.assertTrue(P._LOCK.locked())  # a mask asked for meanwhile waits instead of loading twice
            loaded.append(name)
            P._MODELS[name] = object()

        with patch.dict(P._MODELS, clear=True), patch.dict(P.PRELOAD, state="idle", error=None), \
                patch.object(P, "_model", side_effect=load):
            P.preload()
            self.assertEqual((loaded, P.PRELOAD["state"]), (list(P.MODEL_NAMES), "ready"))
            P.preload()
            self.assertEqual(loaded, list(P.MODEL_NAMES))
        with patch.dict(P._MODELS, clear=True), patch.dict(P.PRELOAD, state="idle", error=None), \
                patch.object(P, "_model", side_effect=RuntimeError("CUDA out of memory")):
            with self.assertRaises(RuntimeError):
                P.preload()
            self.assertEqual(P.PRELOAD, {"state": "failed", "error": "CUDA out of memory"})

    def test_server_preloads_in_the_background_only_for_an_available_sam3_mask(self):
        with patch.object(P, "preload") as preload, patch.object(P, "availability", return_value=(True, "")), \
                patch("builtins.print"):
            self.assertIsNone(U.preload_sam3_mask("classic"))
            U.preload_sam3_mask("sam3").join(5)
            preload.assert_called_once_with()
        with patch.object(P, "preload") as preload, \
                patch.object(P, "availability", return_value=(False, "add-on missing")), patch("builtins.print"):
            U.preload_sam3_mask("sam3").join(5)
            preload.assert_not_called()
        with patch.object(P, "preload", side_effect=RuntimeError("no GPU")), \
                patch.object(P, "availability", return_value=(True, "")), patch("builtins.print") as printed:
            U.preload_sam3_mask("sam3").join(5)  # logged, never raised into the server
            self.assertIn("no GPU", str(printed.call_args))

    def test_fetch_sam3_without_the_extra_explains_instead_of_crashing(self):
        from shp_portrait_tools import fetch_models as F
        with patch.object(F, "fetch_onnx"), patch.object(F, "fetch_sam3", side_effect=ImportError("torch")), \
                patch("builtins.print") as printed:
            self.assertEqual(F.main(["--skip-pose", "--sam3"]), 1)
            self.assertEqual(F.main(["--skip-pose", "--proposed"]), 1)  # its name in v0.3.0
        self.assertIn("sam3-mask extra", str(printed.call_args))


if __name__ == "__main__":
    unittest.main()
