"""Tests for the 2.4.0 agent interface: contract, errors, validator, models."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import contract
import diagnostics
import errors
import model_validation
import mod_validator
import sidecar
from version import CONTRACT_VERSION, STUDIO_VERSION


def write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_addon(root: Path, name="MyMod", config=None, prefix="MyMod", files=None):
    addon = root / name
    addon.mkdir(parents=True, exist_ok=True)
    write(addon / "$PBOPREFIX$", prefix)
    write(addon / "config.cpp", config or """
class CfgPatches {
    class MyMod {
        units[] = {"MyItem"};
        requiredAddons[] = {"DZ_Data"};
    };
};
class MyItem {
    model = "\\\\MyMod\\\\data\\\\box.p3d";
};
""")
    for relative in files or ["data/box.p3d"]:
        target = addon / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"fixture")
    return addon


def mlod_bytes(lods=3, bad_index=False, texture=b"data\\test.paa"):
    out = io.BytesIO()
    out.write(struct.pack("<4sII", b"MLOD", 257, lods))
    for resolution in range(1, lods + 1):
        out.write(struct.pack("<4s6I", b"P3DM", 28, 256, 3, 3, 1, 0))
        out.write(struct.pack("<3fI", 0, 0, 0, 0) * 3)
        out.write(struct.pack("<3f", 0, 1, 0) * 3)
        out.write(struct.pack("<I", 3))
        for index in range(3):
            out.write(struct.pack("<IIff", 99 if bad_index else index, index, 0, 0))
        out.write(bytes(20) + texture + b"\0\0")
        out.write(b"TAGG\x01#EndOfFile#\0")
        out.write(struct.pack("<If", 0, float(resolution)))
    return out.getvalue()


class ContractTests(unittest.TestCase):
    def test_version_matches_package_metadata(self):
        repository = Path(__file__).resolve().parent.parent
        package = json.loads((repository / "package.json").read_text(encoding="utf-8"))
        tauri = json.loads((repository / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))
        self.assertEqual(STUDIO_VERSION, package["version"])
        self.assertEqual(STUDIO_VERSION, tauri["version"])
        cargo = (repository / "src-tauri" / "Cargo.toml").read_text(encoding="utf-8")
        self.assertIn(f'version = "{STUDIO_VERSION}"', cargo)

    def test_cli_contract_has_version_capabilities_and_commands(self):
        result = contract.build_contract()
        self.assertEqual(CONTRACT_VERSION, result["contractVersion"])
        self.assertEqual(STUDIO_VERSION, result["studioVersion"])
        self.assertEqual({"build", "validate", "model", "doctor", "server", "logs", "contract"},
                         set(result["commands"]) & {"build", "validate", "model", "doctor", "server", "logs", "contract"})
        capabilities = {item["id"] for item in result["capabilities"]}
        for name in ("build", "mod-validate", "model-export", "model-validate", "doctor",
                     "server-lifecycle", "logs", "mcp"):
            self.assertIn(name, capabilities)
        self.assertIn("--no-publish", result["commands"]["update"]["flags"])
        for command in result["commands"].values():
            self.assertTrue(command["summary"])

    def test_error_catalog_covers_required_fields(self):
        catalog = contract.build_contract()["errorCodes"]
        for code, value in catalog.items():
            self.assertIn(value["defaultSeverity"], {"error", "warning", "info"}, code)
            self.assertIn(value["stage"], errors.STAGES, code)
            self.assertTrue(value["suggestedAction"], code)

    def test_mcp_manifest_is_versioned_and_unique(self):
        result = contract.build_mcp_contract()
        self.assertEqual(CONTRACT_VERSION, result["contractVersion"])
        names = [tool["name"] for tool in result["tools"]]
        self.assertEqual(len(names), len(set(names)))
        for tool in result["tools"]:
            self.assertEqual("object", tool["inputSchema"]["type"])
            self.assertTrue(tool["cli"])
            self.assertIn("readOnlyHint", tool["annotations"])
        update = next(tool for tool in result["tools"] if tool["name"] == "studio_update")
        self.assertTrue(update["inputSchema"]["properties"]["noPublish"]["default"])
        self.assertIn("--no-publish", update["cli"])

    def test_checked_in_contracts_are_current(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            written = contract.write_contracts(directory)
            for path in written:
                self.assertTrue(Path(path).is_file())
            self.assertEqual(contract.build_contract(),
                             json.loads(Path(written[0]).read_text(encoding="utf-8")))
            self.assertEqual(contract.build_mcp_contract(),
                             json.loads(Path(written[1]).read_text(encoding="utf-8")))


class ErrorTests(unittest.TestCase):
    def test_studio_error_payload(self):
        error = errors.StudioError("PUBLICATION_BLOCKED", "blocked", stage="publish")
        payload = errors.classify(error)
        self.assertEqual("PUBLICATION_BLOCKED", payload["errorCode"])
        self.assertEqual("publish", payload["stage"])
        self.assertEqual("error", payload["severity"])
        self.assertTrue(payload["suggestedAction"])
        self.assertEqual("arguments", errors.classify(errors.StudioError("ARGUMENT_INVALID", "bad flag"))["stage"])

    def test_exception_mapping(self):
        cases = [
            (FileNotFoundError("AddonBuilder.exe"), "TOOLS_MISSING"),
            (PermissionError("denied"), "PERMISSION_DENIED"),
            (TimeoutError("slow"), "OPERATION_TIMEOUT"),
            (json.JSONDecodeError("bad", "{", 1), "JSON_INVALID"),
            (RuntimeError("Another instance of DayZ Mod Studio is running an operation."), "OPERATION_BUSY"),
            (ValueError("Unknown setting · nope"), "SETTING_UNKNOWN"),
            (ValueError("Blender was not found. Install Blender."), "BLENDER_MISSING"),
        ]
        for error, code in cases:
            with self.subTest(error=type(error).__name__):
                payload = errors.classify(error)
                self.assertEqual(code, payload["errorCode"], payload)
                self.assertTrue(payload["suggestedAction"])

    def test_internal_error_has_backend_location(self):
        try:
            raise RuntimeError("unexpected")
        except RuntimeError as error:
            payload = errors.classify(error)
        self.assertEqual("INTERNAL_ERROR", payload["errorCode"])
        self.assertTrue(payload["file"])
        self.assertTrue(payload["line"])

    def test_error_event_keeps_legacy_text(self):
        payload = errors.error_event(FileNotFoundError("x.p3d"))
        self.assertEqual("error", payload["event"])
        self.assertIn("text", payload)
        self.assertIn("errorCode", payload)
        self.assertIn("suggestedAction", payload)


class ValidatorTests(unittest.TestCase):
    def test_valid_addon(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            make_addon(root)
            result = mod_validator.validate_mod(root, ["MyMod"], {})
            self.assertTrue(result["valid"], result)
            self.assertEqual(0, result["summary"]["errors"])
            self.assertEqual(1, result["summary"]["addons"])
            self.assertEqual(["DZ_Data"], result["addons"][0]["requiredAddons"])

    def test_broken_config_classes_and_resources(self):
        config = """
class CfgPatches {
    class MyMod {
        units[] = {"MissingClass"};
        requiredAddons[] = {"Not_A_Real_Mod"};
    };
class Broken {
    model = "\\\\MyMod\\\\data\\\\missing.p3d";
"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            make_addon(root, config=config, files=[])
            result = mod_validator.validate_mod(root, ["MyMod"], {}, strict=True)
            self.assertFalse(result["valid"])
            codes = {item["errorCode"] for item in result["issues"]}
            self.assertIn("CONFIG_INVALID", codes)
            self.assertIn("DEPENDENCY_MISSING", codes)
            self.assertIn("RESOURCE_MISSING", codes)
            self.assertEqual("error", next(item for item in result["issues"]
                                           if item["errorCode"] == "CONFIG_INVALID")["severity"])

    def test_missing_config_and_duplicate_prefix(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Empty").mkdir()
            make_addon(root, "A", prefix="Same")
            make_addon(root, "B", prefix="Same")
            result = mod_validator.validate_mod(root, ["Empty", "A", "B"], {})
            codes = [item["errorCode"] for item in result["issues"]]
            self.assertIn("SOURCES_INVALID", codes)
            self.assertIn("PBO_INVALID", codes)
            self.assertFalse(result["valid"])

    def test_configured_dependency_is_available(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            server = root / "server"
            dependency = server / "SomeMod"
            (dependency / "Addons").mkdir(parents=True)
            (dependency / "Addons" / "SomeMod.pbo").write_bytes(b"pbo")
            make_addon(root, config="""
class CfgPatches {
    class MyMod { units[] = {"MyItem"}; requiredAddons[] = {"SomeMod"}; };
};
class MyItem { model = "\\\\MyMod\\\\data\\\\box.p3d"; };
""")
            result = mod_validator.validate_mod(root, ["MyMod"], {
                "server": str(server), "base": "SomeMod",
            })
            self.assertTrue(result["valid"], result)
            dependency_issues = [item for item in result["issues"] if item["errorCode"] == "DEPENDENCY_MISSING"]
            self.assertEqual([], dependency_issues)

    def test_include_and_rvmat_texture_are_checked(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            addon = make_addon(root, config="""
class CfgPatches { class MyMod { units[] = {"MyItem"}; requiredAddons[] = {}; }; };
class MyItem { model = "\\\\MyMod\\\\data\\\\box.p3d"; };
class MyMaterial { texture = "\\\\MyMod\\\\data\\\\missing_co.paa"; };
""")
            (addon / "extra.cpp").write_text("class Extra { };", encoding="utf-8")
            config = addon / "config.cpp"
            config.write_text(config.read_text(encoding="utf-8") + '#include "extra.cpp"\n', encoding="utf-8")
            (addon / "data" / "mat.rvmat").write_text('texture = "\\\\MyMod\\\\data\\\\missing_co.paa";\n',
                                                      encoding="utf-8")
            config.write_text(config.read_text(encoding="utf-8") + 'class Mat { material = "\\\\MyMod\\\\data\\\\mat.rvmat"; };\n',
                              encoding="utf-8")
            result = mod_validator.validate_mod(root, ["MyMod"], {})
            codes = [item["errorCode"] for item in result["issues"]]
            self.assertIn("RESOURCE_MISSING", codes)
            self.assertEqual("warning", next(item["severity"] for item in result["issues"]
                                             if item["errorCode"] == "RESOURCE_MISSING"))
            missing_include = config.with_name("config.cpp")
            (addon / "extra.cpp").unlink()
            result = mod_validator.validate_mod(root, ["MyMod"], {})
            self.assertTrue(any(item["errorCode"] == "CONFIG_INVALID" and "Included file not found" in item["message"]
                                for item in result["issues"]))
            self.assertTrue(missing_include.is_file())

    def test_missing_configured_dependency_is_an_error(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            make_addon(root)
            result = mod_validator.validate_mod(root, ["MyMod"], {
                "server": str(root / "server"), "base": "MissingMod",
            })
            self.assertFalse(result["valid"])
            self.assertTrue(any(item["errorCode"] == "DEPENDENCY_MISSING" and item["severity"] == "error"
                                for item in result["issues"]))


class ModelTests(unittest.TestCase):
    def test_valid_mlod(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.p3d"
            path.write_bytes(mlod_bytes())
            result = model_validation.validate_model(path)
            self.assertTrue(result["valid"], result)
            self.assertEqual("MLOD", result["format"])
            self.assertEqual(3, result["lodCount"])
            self.assertEqual(3, len(result["lods"]))
            self.assertEqual(1, result["lods"][0]["triangles"])

    def test_bad_mlod_index(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.p3d"
            path.write_bytes(mlod_bytes(bad_index=True))
            result = model_validation.validate_model(path)
            self.assertFalse(result["valid"])
            self.assertEqual("P3D_INVALID", result["issues"][0]["errorCode"])

    def test_odol_is_header_only(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bin.p3d"
            path.write_bytes(struct.pack("<4sII", b"ODOL", 56, 3) + bytes(32))
            result = model_validation.validate_model(path)
            self.assertTrue(result["valid"])
            self.assertEqual("ODOL", result["format"])
            self.assertEqual("header", result["validationLevel"])
            self.assertTrue(any(item["severity"] == "warning" for item in result["issues"]))

    def test_missing_model_is_structured(self):
        result = model_validation.validate_model("missing.p3d")
        self.assertFalse(result["valid"])
        self.assertEqual("MODEL_NOT_FOUND", result["issues"][0]["errorCode"])


class SafetyTests(unittest.TestCase):
    def test_no_publish_blocks_publication_actions(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(errors.StudioError) as raised:
                sidecar.operate(Path(directory), {"action": "publish", "noPublish": True},
                                lambda *args, **kwargs: None)
            self.assertEqual("PUBLICATION_BLOCKED", raised.exception.code)
            self.assertEqual("publish", raised.exception.stage)

    def test_no_publish_flag_is_accepted_before_or_after_command(self):
        captured = {}

        def fake_operate(root, request, emit, report_only=False):
            captured.update(request)
            return {"status": "complete", "next": {"action": "status"}, "log": "log", "seconds": 0}

        with tempfile.TemporaryDirectory() as directory, \
                patch.object(sidecar, "operate", side_effect=fake_operate), \
                patch("sys.stdout", new_callable=io.StringIO):
            for arguments in (["--project", directory, "--no-publish", "--json", "update"],
                              ["--project", directory, "--json", "update", "--no-publish"]):
                with self.subTest(arguments=arguments):
                    captured.clear()
                    self.assertEqual(0, sidecar.terminal(arguments))
                    self.assertTrue(captured.get("noPublish"))

    def test_log_selection_and_tail(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state"
            (state / "logs").mkdir(parents=True)
            (state / "operations").mkdir()
            log = state / "logs" / "20261130-120000-aaaaaaaa.log"
            log.write_text("line1\nline2\nline3\n", encoding="utf-8")
            (state / "operations" / "20261130-120000-aaaaaaaa.json").write_text(
                json.dumps({"action": "test", "status": "complete", "buildId": "20261130-120000-aaaaaaaa"}),
                encoding="utf-8")
            with patch.object(sidecar, "state", return_value=state):
                rows = sidecar.log_records(Path(directory))
                self.assertEqual(1, len(rows))
                self.assertEqual("20261130-120000-aaaaaaaa", sidecar.select_log(Path(directory)).stem)
                self.assertEqual(log, sidecar.select_log(Path(directory), "20261130-120000-aaaaaaaa"))
                self.assertEqual("line2\nline3", sidecar.read_log_file(log, 2))


class DoctorTests(unittest.TestCase):
    def test_doctor_smoke(self):
        result = diagnostics.diagnose(None)
        self.assertEqual("1.0.0", result["schemaVersion"])
        self.assertEqual(STUDIO_VERSION, result["studioVersion"])
        self.assertIn("checks", result)
        self.assertIn("summary", result)
        self.assertTrue(any(item["id"] == "state" for item in result["checks"]))

    def test_doctor_reports_project_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            make_addon(root)
            result = diagnostics.diagnose(root)
            addon = next(item for item in result["checks"] if item["id"] == "addon:MyMod")
            self.assertEqual("ok", addon["status"])
            self.assertTrue(any(item["id"] == "project" for item in result["checks"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
