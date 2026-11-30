"""Structured, agent-readable errors for every Studio entry point.

The CLI used to emit only ``{"event": "error", "text": "..."}``.  Agents need
stable machine fields, so every failure now carries an error code, the stage
that failed, the offending file (when known), severity and a concrete next
action.  Human text is kept unchanged for compatibility with the desktop app.
"""
from __future__ import annotations

import contextvars
import json
from pathlib import Path
import traceback

STAGES = (
    "arguments", "project", "settings", "sources", "dependencies", "validation",
    "build", "sign", "package", "install", "test", "server", "client", "publish",
    "remote", "model", "texture", "logs", "contract", "internal",
)

# code -> (default severity, retryable, suggested action)
ERROR_CODES = {
    "ARGUMENT_INVALID": ("error", False,
                         "Run the command with --help and use exact flags. Global flags go before the command."),
    "PROJECT_NOT_FOUND": ("error", False,
                          "Pass an absolute path with --project, or open the project in the Studio GUI first."),
    "PROJECT_NOT_CONFIGURED": ("error", False,
                               "Complete the GUI setup wizard or set the addons key with config --set."),
    "SETTING_UNKNOWN": ("error", False,
                        "List valid keys with `dayz-backend.exe --json config`, then set an existing key."),
    "SETTING_INVALID": ("error", False,
                        "Check the value type and allowed range in the contract (`contract --json`)."),
    "SOURCES_INVALID": ("error", False,
                        "Choose a mod folder that contains an addon with config.cpp and a CfgPatches class."),
    "CONFIG_INVALID": ("error", False,
                       "Fix the reported config.cpp line, then run validate again."),
    "DEPENDENCY_MISSING": ("error", True,
                           "Add the missing dependency to base/server_only, subscribe to its Workshop item, or remove the requiredAddons entry."),
    "RESOURCE_MISSING": ("warning", True,
                         "Add the referenced file to the addon or correct the path in config.cpp."),
    "TOOLS_MISSING": ("error", False,
                      "Set the DayZ Tools folder (`config --set tools \"...\"`) and verify AddonBuilder.exe and DsUtils exist."),
    "SIGNING_REQUIRED": ("error", False,
                         "Enable signing and select a matching .biprivatekey/.bikey pair in the shared profile."),
    "SIGNING_FAILED": ("error", True,
                       "Verify the key pair and re-run the build; inspect the signature tool output in the log."),
    "BUILD_FAILED": ("error", True,
                     "Read the AddonBuilder section of the log, fix the first reported config/PBO error, then rebuild."),
    "PBO_INVALID": ("error", False,
                    "Check the addon prefix, config.cpp and staged files; rebuild after fixing the PBO inputs."),
    "PACKAGE_STALE": ("error", False,
                      "Rebuild with `build` or `update`; sources or settings changed after the package was created."),
    "TEST_NOT_READY": ("error", True,
                       "Inspect the server log and the readiness checks, fix the first failure, then run update again."),
    "SERVER_NOT_RUNNING": ("error", True,
                           "Start a local test with `update`, or check the configured server paths."),
    "SERVER_STOP_UNSAFE": ("error", False,
                           "Do not force-kill. Use the Studio server page or close the other DayZ session manually."),
    "OPERATION_BUSY": ("error", True,
                       "Wait for the current Studio operation to finish, then retry. Do not delete the operation lock."),
    "OPERATION_TIMEOUT": ("error", True,
                          "Inspect the log; increase the timeout only for a genuinely slow machine, then retry."),
    "PUBLICATION_BLOCKED": ("error", False,
                            "Remove --no-publish only when the user explicitly approves publication."),
    "PUBLICATION_UNCERTAIN": ("error", False,
                              "Check the item in Steam before retrying; do not republish an uncertain result."),
    "WORKSHOP_INVALID": ("error", False,
                         "Verify the Workshop item ID, ownership (SteamID64) and the DayZ tag."),
    "REMOTE_ERROR": ("error", True,
                     "Run `remote-check`, verify SSH/SFTP/systemd settings, then retry."),
    "REMOTE_UNKNOWN": ("error", False,
                       "Inspect the remote server state before retrying; an unknown result is not a failure you can repeat blindly."),
    "MODEL_INVALID": ("error", False,
                      "Open the model in the P3D viewer, fix the reported LOD/texture issue, then re-export."),
    "MODEL_NOT_FOUND": ("error", False,
                        "Pass an existing .p3d or .glb path with the correct extension."),
    "MODEL_EXPORT_FAILED": ("error", True,
                            "Inspect the Blender log excerpt, fix the source GLB, then export again."),
    "BLENDER_MISSING": ("error", False,
                        "Install Blender or set the DAYZ_BLENDER environment variable to blender.exe."),
    "P3D_INVALID": ("error", False,
                    "Use an editable MLOD P3D generated by Studio, or fix the reported structural issue."),
    "TEXTURE_FAILED": ("error", True,
                       "Check ImageToPAA output and the source image format; retry the failed files only."),
    "LOG_NOT_FOUND": ("error", False,
                      "List logs with `logs --list`, then select an existing operation or run the operation again."),
    "FILE_NOT_FOUND": ("error", False,
                       "Verify the path exists and is inside the expected project or state folder."),
    "PATH_INVALID": ("error", False,
                     "Use an absolute path that is not a symlink/junction and does not overlap the source project."),
    "PERMISSION_DENIED": ("error", False,
                          "Close the process holding the file or choose a writable folder; do not run as a different user."),
    "JSON_INVALID": ("error", False,
                     "Fix the JSON file syntax; the reported file and line identify the first invalid token."),
    "ENCODING_INVALID": ("error", False,
                         "Save the file as UTF-8 (with or without BOM) and retry."),
    "DEPENDENCY_PYTHON_MISSING": ("error", False,
                                  "Install the missing Python package in the same interpreter used to run the backend."),
    "INTERNAL_ERROR": ("error", True,
                       "Run the same command with --json --verbose, then attach the log and the contract version to the report."),
}

STAGE_FOR_CODE = {
    "ARGUMENT_INVALID": "arguments",
    "PROJECT_NOT_FOUND": "project", "PROJECT_NOT_CONFIGURED": "project",
    "SETTING_UNKNOWN": "settings", "SETTING_INVALID": "settings",
    "SOURCES_INVALID": "sources", "CONFIG_INVALID": "validation",
    "DEPENDENCY_MISSING": "dependencies", "RESOURCE_MISSING": "validation",
    "TOOLS_MISSING": "build", "SIGNING_REQUIRED": "sign", "SIGNING_FAILED": "sign",
    "BUILD_FAILED": "build", "PBO_INVALID": "build", "PACKAGE_STALE": "package",
    "TEST_NOT_READY": "test", "SERVER_NOT_RUNNING": "server", "SERVER_STOP_UNSAFE": "server",
    "OPERATION_BUSY": "internal", "OPERATION_TIMEOUT": "internal",
    "PUBLICATION_BLOCKED": "publish", "PUBLICATION_UNCERTAIN": "publish",
    "WORKSHOP_INVALID": "publish", "REMOTE_ERROR": "remote", "REMOTE_UNKNOWN": "remote",
    "MODEL_INVALID": "model", "MODEL_NOT_FOUND": "model", "MODEL_EXPORT_FAILED": "model",
    "BLENDER_MISSING": "model", "P3D_INVALID": "model", "TEXTURE_FAILED": "texture",
    "LOG_NOT_FOUND": "logs", "FILE_NOT_FOUND": "internal", "PATH_INVALID": "internal",
    "PERMISSION_DENIED": "internal", "JSON_INVALID": "internal",
    "ENCODING_INVALID": "internal", "DEPENDENCY_PYTHON_MISSING": "internal",
}

_current_stage = contextvars.ContextVar("dayz_studio_stage", default="internal")


def set_stage(stage):
    """Set the stage used by subsequent error classification in this context."""
    if stage in STAGES:
        _current_stage.set(stage)
    return stage


def get_stage():
    return _current_stage.get()


class StudioError(RuntimeError):
    """An expected failure with a stable machine contract."""

    def __init__(self, code, message, *, stage=None, file=None, line=None,
                 severity=None, suggested_action=None, details=None):
        super().__init__(str(message))
        if code not in ERROR_CODES:
            raise ValueError(f"Unknown Studio error code: {code}")
        self.code = code
        self.message = str(message)
        self.stage = stage or STAGE_FOR_CODE.get(code, _current_stage.get())
        self.file = str(file) if file not in (None, "") else None
        self.line = int(line) if line not in (None, "") else None
        self.severity = severity or ERROR_CODES[code][0]
        self.suggested_action = suggested_action or ERROR_CODES[code][2]
        self.details = details

    def payload(self):
        result = {
            "errorCode": self.code,
            "stage": self.stage,
            "file": self.file,
            "line": self.line,
            "severity": self.severity,
            "suggestedAction": self.suggested_action,
            "message": self.message,
        }
        if self.details:
            result["details"] = self.details
        return result


def _backend_frame(error):
    frames = traceback.extract_tb(error.__traceback__)
    for frame in reversed(frames):
        path = Path(frame.filename)
        if path.name in {"sidecar.py", "contract.py", "mod_validator.py", "model_validation.py",
                         "diagnostics.py", "errors.py"} or "backend" in path.parts:
            return str(path), int(frame.lineno)
    return None, None


def _message(error):
    return str(error).strip() or error.__class__.__name__


def classify(error, *, stage=None, file=None, line=None,
             severity=None, suggested_action=None, details=None):
    """Return the camelCase diagnostic dictionary for any exception."""
    if isinstance(error, StudioError):
        result = error.payload()
        if stage:
            result["stage"] = stage
        if file:
            result["file"] = str(file)
        if line is not None:
            result["line"] = int(line)
        if severity:
            result["severity"] = severity
        if suggested_action:
            result["suggestedAction"] = suggested_action
        return result

    message = _message(error)
    lowered = message.lower()
    code = None

    if isinstance(error, FileNotFoundError):
        filename = getattr(error, "filename", None) or message
        if "addonbuilder" in str(filename).lower():
            code = "TOOLS_MISSING"
        elif ".p3d" in str(filename).lower() or ".glb" in str(filename).lower():
            code = "MODEL_NOT_FOUND"
        else:
            code = "FILE_NOT_FOUND"
    elif isinstance(error, PermissionError):
        code = "PERMISSION_DENIED"
    elif isinstance(error, IsADirectoryError) or isinstance(error, NotADirectoryError):
        code = "PATH_INVALID"
    elif isinstance(error, TimeoutError):
        code = "OPERATION_TIMEOUT"
    elif isinstance(error, ModuleNotFoundError):
        code = "DEPENDENCY_PYTHON_MISSING"
    elif isinstance(error, json.JSONDecodeError):
        code = "JSON_INVALID"
        line = line or getattr(error, "lineno", None)
    elif isinstance(error, UnicodeDecodeError):
        code = "ENCODING_INVALID"
    elif "another instance" in lowered or "operation lock" in lowered:
        code = "OPERATION_BUSY"
    elif "unknown setting" in lowered or "невідомий ключ налаштувань" in lowered:
        code = "SETTING_UNKNOWN"
    elif "порожнє поле" in lowered or "required setting is empty" in lowered:
        code = "SETTING_INVALID"
    elif "addonbuilder not found" in lowered or "addonbuilder не знайдено" in lowered:
        code = "TOOLS_MISSING"
    elif "blender was not found" in lowered or "blender не знайдено" in lowered:
        code = "BLENDER_MISSING"
    elif "p3d" in lowered and ("invalid" in lowered or "пошкоджен" in lowered or "unsupported" in lowered):
        code = "P3D_INVALID"
    elif "glb" in lowered or "p3d" in lowered:
        code = "MODEL_INVALID"
    elif "addonbuilder" in lowered or "build failed" in lowered or "не зміг зібрати" in lowered:
        code = "BUILD_FAILED"
    elif "signature" in lowered or "підпис" in lowered:
        code = "SIGNING_FAILED"
    elif "verify signatures" in lowered or "verifySignatures" in message:
        code = "SIGNING_REQUIRED"
    elif "workshop" in lowered or "steam" in lowered:
        code = "WORKSHOP_INVALID"
    elif "remote" in lowered or "ssh" in lowered or "sftp" in lowered:
        code = "REMOTE_ERROR"
    elif "udp-порт" in lowered or "udp port" in lowered or "port" in lowered and "busy" in lowered:
        code = "TEST_NOT_READY"
    elif "readiness" in lowered or "готов" in lowered or "server" in lowered:
        code = "TEST_NOT_READY"
    elif "config.cpp" in lowered or "cfgpatches" in lowered:
        code = "CONFIG_INVALID"
    elif "dependency" in lowered or "залежність" in lowered:
        code = "DEPENDENCY_MISSING"
    elif "log" in lowered and ("not found" in lowered or "немає" in lowered):
        code = "LOG_NOT_FOUND"
    else:
        code = "INTERNAL_ERROR"

    default_severity, _retryable, default_action = ERROR_CODES[code]
    resolved_file = file if file not in (None, "") else getattr(error, "filename", None)
    resolved_line = line
    if not resolved_file and code == "INTERNAL_ERROR":
        resolved_file, resolved_line = _backend_frame(error)
    result = {
        "errorCode": code,
        "stage": stage or STAGE_FOR_CODE.get(code, _current_stage.get()),
        "file": str(resolved_file) if resolved_file not in (None, "") else None,
        "line": int(resolved_line) if resolved_line not in (None, "") else None,
        "severity": severity or default_severity,
        "suggestedAction": suggested_action or default_action,
        "message": message,
    }
    if details:
        result["details"] = details
    return result


def error_event(error, *, stage=None, **context):
    """JSONL event payload with legacy ``text`` plus the structured diagnostic."""
    diagnostic = classify(error, stage=stage, **context)
    return {"event": "error", "text": diagnostic["message"], "error": diagnostic, **{
        key: value for key, value in diagnostic.items() if key != "message"
    }}


def flat(report, diagnostic):
    """Merge structured fields into an operation report (legacy keys preserved)."""
    report["error"] = diagnostic["message"]
    report["errorCode"] = diagnostic["errorCode"]
    report["stage"] = diagnostic["stage"]
    report["file"] = diagnostic["file"]
    report["line"] = diagnostic["line"]
    report["severity"] = diagnostic["severity"]
    report["suggestedAction"] = diagnostic["suggestedAction"]
    if diagnostic.get("details"):
        report["details"] = diagnostic["details"]
    return report


def code_catalog():
    """Machine-readable catalog used by the CLI contract and MCP manifest."""
    return {
        code: {
            "defaultSeverity": values[0],
            "retryable": values[1],
            "suggestedAction": values[2],
            "stage": STAGE_FOR_CODE.get(code, "internal"),
        }
        for code, values in sorted(ERROR_CODES.items())
    }
