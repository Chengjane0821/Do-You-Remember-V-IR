"""Run with python Verification/test_submission.py. No Unity installation required."""
import io
import json
import runpy
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch


class SubmissionTests(unittest.TestCase):
    """Exercise the real checker against a disposable miniature project."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.tracked = set()
        self.script = self.root / "Verification/check_submission.py"
        self.script.parent.mkdir()
        shutil.copyfile(Path(__file__).with_name(self.script.name), self.script)
        self.write("README.md", "Unity 6000.0.80f1")
        self.write("Verification/README.md", "# Results")
        self.write("ProjectSettings/ProjectVersion.txt", "m_EditorVersion: 6000.0.80f1")
        for name in ("manifest", "packages-lock"):
            self.write(f"Packages/{name}.json", json.dumps({"dependencies": {"core": {}}}))
        self.settings = "ProjectSettings/EditorBuildSettings.asset"
        self.paths = []
        for name in ("rpgpp_lt_scene_1.0", "EldersHouse", "AlchemistsHouse",
                     "CarpentersHouse", "TechniciansHouse", "ClockmakersHouse",
                     "AbandonedHouse"):
            self.add_scene(f"Assets/Scenes/{name}.unity")

    def write(self, path, text, tracked=True):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))
        if tracked:
            self.tracked.add(path)

    def add_scene(self, path, enabled=1):
        self.paths.append(path)
        guid = f"{len(self.paths):032x}"
        self.write(path, "scene")
        self.write(path + ".meta", f"guid: {guid}\n")
        with (self.root / self.settings).open("a", encoding="utf-8") as stream:
            stream.write(f"  - enabled: {enabled}\n    path: {path}\n    guid: {guid}\n")
        self.tracked.add(self.settings)

    def change(self, path, old, new):
        text = (self.root / path).read_text(encoding="utf-8")
        self.assertIn(old, text)
        self.write(path, text.replace(old, new, 1))

    def check(self):
        listing = ("\0".join(sorted(self.tracked)) + "\0").encode()
        with patch("subprocess.check_output", return_value=listing), redirect_stdout(io.StringIO()):
            runpy.run_path(str(self.script))

    def reject(self, reason):
        with self.assertRaisesRegex(SystemExit, reason):
            self.check()

    def test_valid_minimal_project(self):
        self.check()

    def test_outdated_unity_version(self):
        self.write("README.md", "Unity 2022")
        self.reject("documented Unity version")

    def test_utf8_bom_in_version_file(self):
        self.write("ProjectSettings/ProjectVersion.txt", "\ufeffm_EditorVersion: 6000.0.80f1")
        self.check()

    def test_missing_locked_package(self):
        self.write("Packages/packages-lock.json", '{"dependencies": {}}')
        self.reject("Missing from Unity package lock")

    def test_transitive_package_in_lock(self):
        self.write("Packages/packages-lock.json", '{"dependencies": {"core": {}, "extra": {}}}')
        self.check()

    def test_empty_build_list(self):
        self.write(self.settings, "")
        self.reject("scene format")

    def test_invalid_scene_flag(self):
        self.change(self.settings, "enabled: 1", "enabled: 2")
        self.reject("scene format")

    def test_truncated_scene_guid(self):
        self.change(self.settings, "guid: 000", "guid: 0")
        self.reject("scene format")

    def test_disabled_entry_point(self):
        self.change(self.settings, "enabled: 1", "enabled: 0")
        self.reject("startup scene")

    def test_wrong_startup_directory(self):
        self.change(self.settings, "Assets/Scenes/", "Assets/Other/")
        self.reject("startup scene")

    def test_disabled_house(self):
        entry = f"enabled: 1\n    path: {self.paths[1]}"
        self.change(self.settings, entry, entry.replace("enabled: 1", "enabled: 0"))
        self.reject("missing destinations")

    def test_missing_final_house(self):
        self.change(self.settings, "AbandonedHouse", "UnusedHouse")
        self.reject("AbandonedHouse")

    def test_duplicate_scene_in_another_folder(self):
        self.add_scene("Assets/Other/EldersHouse.unity")
        self.reject("Ambiguous")

    def test_case_insensitive_scene_collision(self):
        self.add_scene("Assets/Other/eldershouse.unity")
        self.reject("Ambiguous")

    def test_disabled_duplicate_scene(self):
        self.add_scene("Assets/Other/EldersHouse.unity", enabled=0)
        self.check()

    def test_missing_scene_file(self):
        (self.root / self.paths[2]).unlink()
        self.reject("Scene does not exist")

    def test_missing_disabled_sample(self):
        self.add_scene("Assets/Sample.unity", enabled=0)
        (self.root / self.paths[-1]).unlink()
        self.reject("Scene does not exist")

    def test_mismatched_scene_metadata(self):
        self.write(self.paths[1] + ".meta", "guid: " + "f" * 32)
        self.reject("Incorrect GUID")

    def test_untracked_scene(self):
        self.tracked.remove(self.paths[1])
        self.reject("Untracked scene")

    def test_untracked_meta(self):
        self.tracked.remove(self.paths[2] + ".meta")
        self.reject("Untracked scene")

    def test_private_environment(self):
        self.tracked.add("raspberry_pi/.env")
        self.reject("Local Pi")

    def test_camera_evidence(self):
        self.tracked.add("raspberry_pi/evidence/day/frame.jpg")
        self.reject("Local Pi")

    def test_example_environment(self):
        self.tracked.add("raspberry_pi/.env.example")
        self.check()

    def test_evidence_module(self):
        self.tracked.add("raspberry_pi/app/evidence.py")
        self.check()

    def test_torch_weights(self):
        self.tracked.add("raspberry_pi/models/model.pt")
        self.reject("Model weight")

    def test_nested_onnx_weights(self):
        self.tracked.add("raspberry_pi/models/custom/model.onnx")
        self.reject("Model weight")

    def test_model_documentation(self):
        self.tracked.add("raspberry_pi/models/README.md")
        self.check()

    def test_finder_metadata(self):
        self.tracked.add("Assets/.DS_Store")
        self.reject("Local artifact")

    def test_windows_thumbnails(self):
        self.tracked.add("Assets/Thumbs.db")
        self.reject("Local artifact")

    def test_office_lock(self):
        self.tracked.add("Slides/~$deck.pptx")
        self.reject("Local artifact")

    def test_maya_cache(self):
        self.tracked.add("Assets/.mayaSwatches/file.swatch")
        self.reject("Local artifact")

    def test_test_progress(self):
        self.tracked.add("Verification/run-progress.txt")
        self.reject("Test state")

    def test_automation_status(self):
        self.tracked.add("Verification/run.status")
        self.reject("Test state")

    def test_backup_save(self):
        self.tracked.add("Verification/save.json.bak")
        self.reject("Test state")

    def test_temporary_save(self):
        self.tracked.add("Verification/house-test-save.json")
        self.reject("Test state")

    def test_final_report(self):
        self.tracked.add("Verification/run-results.xml")
        self.check()

    def test_remote_url(self):
        self.write("README.md", "6000.0.80f1 [guide](https://example.org/guide)")
        self.check()

    def test_section_anchor(self):
        self.write("README.md", "6000.0.80f1 [guide](#setup)")
        self.check()

    def test_file_anchor(self):
        self.write("README.md", "6000.0.80f1 [guide](README.md#setup)")
        self.check()

    def test_missing_document(self):
        self.write("README.md", "6000.0.80f1 [guide](missing.md)")
        self.reject("missing")

    def test_untracked_document(self):
        self.write("local.md", "", tracked=False)
        self.write("README.md", "6000.0.80f1 [guide](local.md)")
        self.reject("untracked link")

    def test_tracked_directory(self):
        self.write("README.md", "6000.0.80f1 [guide](Assets/Scenes)")
        self.check()

    def test_directory_with_only_local_files(self):
        self.write("local/a.txt", "", tracked=False)
        self.write("README.md", "6000.0.80f1 [guide](local)")
        self.reject("untracked link")

    def test_unicode_document(self):
        self.write("說明.md", "測試")
        self.write("README.md", "6000.0.80f1 [guide](說明.md)")
        self.check()

    def test_file_with_spaces(self):
        self.write("Team Notes.md", "")
        self.write("README.md", "6000.0.80f1 [guide](Team Notes.md)")
        self.check()

    def test_parent_readme_link(self):
        self.write("Verification/README.md", "[project](../README.md)")
        self.check()

    def test_shell_crlf(self):
        self.write("raspberry_pi/scripts/start.sh", "line\r\n")
        self.reject("Expected LF")

    def test_shell_lf(self):
        self.write("raspberry_pi/scripts/start.sh", "line\n")
        self.check()

    def test_systemd_crlf(self):
        self.write("raspberry_pi/systemd/app.service", "line\r\n")
        self.reject("Expected LF")

    def test_systemd_lf(self):
        self.write("raspberry_pi/systemd/app.service", "line\n")
        self.check()


if __name__ == "__main__":
    unittest.main()
