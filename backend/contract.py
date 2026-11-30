"""Versioned machine contract for the CLI and the future MCP server.

The contract is generated from this module, not from prose, so tests can prove
that the CLI, the skill pack and the MCP surface describe the same commands.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from errors import code_catalog
from version import CONTRACT_SCHEMA, CONTRACT_VERSION, MCP_PROTOCOL_VERSION, PRODUCT, STUDIO_VERSION

GLOBAL_FLAGS = [
    {"name": "--project", "value": "DIR", "description": "Project source root. Mutually exclusive with --recent."},
    {"name": "--recent", "value": None, "description": "Last project opened in this Studio installation."},
    {"name": "--language", "value": "en|uk", "description": "Output language."},
    {"name": "--json", "value": None, "description": "Newline-delimited JSON events; recommended for agents."},
    {"name": "--verbose", "value": None, "description": "Stream full log text in human mode."},
    {"name": "--no-publish", "value": None,
     "description": "Hard veto for Workshop publication. Accepted before or after the command and overrides saved settings."},
]

EXIT_CODES = {
    "0": "Success. Read-only command completed, operation status=complete, or textures had no per-file errors.",
    "1": "Failure. Structured error or incomplete operation. Inspect the result/error event before retrying.",
    "2": "Argument syntax error from argparse (unknown command/flag or missing value).",
}

# flags shared by read-only and operation commands
_JSON = {"--json": "boolean"}
_NO_PUBLISH = {"--no-publish": "boolean"}

COMMANDS = {
    "contract": {
        "summary": "Print the versioned CLI/MCP contract.",
        "capabilities": ["contract", "mcp"],
        "requiresProject": False,
        "mutates": False,
        "flags": {"--mcp": "boolean", "--write": "DIR"},
    },
    "doctor": {
        "summary": "Diagnose the Studio environment and project configuration.",
        "capabilities": ["doctor"],
        "requiresProject": False,
        "mutates": False,
        "flags": {"--strict": "boolean"},
    },
    "validate": {
        "summary": "Validate addons, config.cpp structure, classes, dependencies and resource paths.",
        "capabilities": ["mod-validate"],
        "requiresProject": False,
        "mutates": False,
        "flags": {"--strict": "boolean", "--addon": "PATH (repeatable)"},
    },
    "model": {
        "summary": "Export a GLB to a DayZ visual P3D or validate a P3D/MLOD file.",
        "capabilities": ["model-export", "model-validate"],
        "requiresProject": False,
        "mutates": True,
        "subcommands": {
            "export": {"flags": {"path": "GLB file", "--output": "DIR"}},
            "validate": {"flags": {"path": "P3D file"}},
        },
    },
    "server": {
        "summary": "Read the status of, or safely stop, the local test server owned by this Studio.",
        "capabilities": ["server-lifecycle"],
        "requiresProject": True,
        "mutates": True,
        "subcommands": {
            "status": {"flags": _JSON},
            "stop": {"flags": _JSON},
            "force-stop": {"flags": _JSON, "--yes": "boolean"},
        },
    },
    "logs": {
        "summary": "List or read operation logs.",
        "capabilities": ["logs"],
        "requiresProject": True,
        "mutates": False,
        "flags": {"--list": "boolean", "--operation": "ID", "--tail": "LINES"},
    },
    "status": {
        "summary": "Show readiness, selected package and the latest result.",
        "capabilities": ["status"], "requiresProject": True, "mutates": False, "flags": _JSON,
    },
    "history": {
        "summary": "Show the last 20 GUI/CLI operations.",
        "capabilities": ["history"], "requiresProject": True, "mutates": False, "flags": _JSON,
    },
    "config": {
        "summary": "Read or change project settings shared with the GUI.",
        "capabilities": ["settings"], "requiresProject": True, "mutates": True,
        "flags": {"--get": "KEY", "--set": "KEY VALUE (repeatable)"},
    },
    "keys": {
        "summary": "Generate a signing key pair.",
        "capabilities": ["sign"], "requiresProject": True, "mutates": True,
        "flags": {"name": "KEY NAME"},
    },
    "build": {
        "summary": "Build, sign and verify a package without installing it.",
        "capabilities": ["build", "sign"], "requiresProject": True, "mutates": True, "flags": _JSON,
    },
    "quick": {
        "summary": "Build, sign and install locally (F5).",
        "capabilities": ["build", "sign", "install"], "requiresProject": True, "mutates": True,
        "flags": _JSON,
    },
    "update": {
        "summary": "Build, install, start a local test and optionally publish to Workshop.",
        "capabilities": ["build", "sign", "install", "test", "publish"],
        "requiresProject": True, "mutates": True,
        "flags": {**_JSON, **_NO_PUBLISH},
        "aliases": ["test"],
    },
    "deploy": {
        "summary": "Install the last built package locally.",
        "capabilities": ["install"], "requiresProject": True, "mutates": True, "flags": _JSON,
    },
    "launch": {
        "summary": "Start the locally installed package.",
        "capabilities": ["test"], "requiresProject": True, "mutates": True, "flags": _JSON,
    },
    "retry": {
        "summary": "Resume an interrupted local update.",
        "capabilities": ["test"], "requiresProject": True, "mutates": True, "flags": _JSON,
    },
    "rollback": {
        "summary": "Restore the previous local installation.",
        "capabilities": ["install"], "requiresProject": True, "mutates": True, "flags": _JSON,
    },
    "remote": {
        "summary": "Deploy the selected verified build to the configured Linux server.",
        "capabilities": ["remote-deploy"], "requiresProject": True, "mutates": True,
        "flags": {"--build-id": "BUILD ID", "--no-publish": "boolean"},
    },
    "remote-check": {
        "summary": "Verify SSH/systemd/sudo prerequisites without uploading.",
        "capabilities": ["remote-deploy"], "requiresProject": True, "mutates": False, "flags": _JSON,
    },
    "steam-owner": {
        "summary": "Resolve the active Steam account's SteamID64.",
        "capabilities": ["workshop"], "requiresProject": True, "mutates": False, "flags": _JSON,
    },
    "workshop-check": {
        "summary": "Check that the selected Workshop item is DayZ and owned by the active account.",
        "capabilities": ["workshop"], "requiresProject": True, "mutates": False, "flags": _JSON,
    },
    "publish": {
        "summary": "Publish the verified package for the current sources.",
        "capabilities": ["publish"], "requiresProject": True, "mutates": True,
        "flags": {**_JSON, **_NO_PUBLISH},
    },
    "create-workshop": {
        "summary": "Create the first Workshop item and publish it after explicit approval.",
        "capabilities": ["publish"], "requiresProject": True, "mutates": True,
        "flags": {**_JSON, **_NO_PUBLISH},
    },
    "retry-publish": {
        "summary": "Retry publishing the same package after a failed attempt.",
        "capabilities": ["publish"], "requiresProject": True, "mutates": True,
        "flags": {**_JSON, **_NO_PUBLISH},
    },
    "textures": {
        "summary": "Convert 1-100 PNG/JPG/TGA images to PAA, or PAA to PNG.",
        "capabilities": ["texture-convert"], "requiresProject": False, "mutates": True,
        "flags": {"files": "1-100 files", "--output": "DIR", "--tools": "DIR",
                  "--show-output": "boolean", "--open": "boolean"},
    },
}

CAPABILITIES = {
    "build": "Compile addons with AddonBuilder into PBOs.",
    "sign": "Sign PBOs and verify signatures with DayZ Tools.",
    "install": "Install a verified package into local client/server folders.",
    "test": "Start a local server and evaluate CE/UDP readiness.",
    "server-lifecycle": "Read and safely stop only processes owned by this Studio.",
    "publish": "Create and publish Steam Workshop items.",
    "remote-deploy": "Transactional Linux deployment over SSH/SFTP.",
    "texture-convert": "Batch convert images to PAA and PAA to PNG.",
    "model-export": "Export a textured GLB to visual P3D LODs.",
    "model-validate": "Structurally validate MLOD/ODOL model files.",
    "mod-validate": "Validate config.cpp, classes, dependencies and resource paths.",
    "doctor": "Diagnose tools, paths, permissions and project readiness.",
    "logs": "List and read operation logs with bounded tails.",
    "status": "Read project readiness and selected build evidence.",
    "history": "Read recent operation records.",
    "settings": "Read and write project settings shared with the GUI.",
    "contract": "Read the versioned machine contract.",
    "mcp": "Expose the future MCP tool manifest.",
}

MODEL_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "project": {"type": "string", "description": "Absolute project directory."},
        "noPublish": {"type": "boolean", "default": True,
                      "description": "Hard veto for Workshop publication (default true for agents)."},
        "json": {"type": "boolean", "default": True},
    },
}

MCP_TOOLS = [
    {
        "name": "studio_contract",
        "description": "Return the DayZ Mod Studio contract: version, commands, capabilities, error codes and MCP tools.",
        "inputSchema": {"type": "object", "additionalProperties": False, "properties": {}},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
        "cli": ["--json", "contract"],
    },
    {
        "name": "studio_status",
        "description": "Read project readiness, selected build and latest operation evidence.",
        "inputSchema": {
            "type": "object", "additionalProperties": False, "required": ["project"],
            "properties": {"project": {"type": "string"}},
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
        "cli": ["--project", "{project}", "--json", "status"],
    },
    {
        "name": "studio_doctor",
        "description": "Diagnose the Studio environment, tools, paths and project without changing files.",
        "inputSchema": {
            "type": "object", "additionalProperties": False,
            "properties": {"project": {"type": "string"}, "strict": {"type": "boolean", "default": False}},
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
        "cli": ["--project", "{project}", "--json", "doctor"],
    },
    {
        "name": "studio_validate_mod",
        "description": "Validate config.cpp structure, classes, dependencies and resource paths. Read-only.",
        "inputSchema": {
            "type": "object", "additionalProperties": False, "required": ["project"],
            "properties": {"project": {"type": "string"}, "strict": {"type": "boolean", "default": False}},
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
        "cli": ["--project", "{project}", "--json", "validate"],
    },
    {
        "name": "studio_build",
        "description": "Build, sign and verify a package. Does not install, test or publish.",
        "inputSchema": {
            "type": "object", "additionalProperties": False, "required": ["project"],
            "properties": {"project": {"type": "string"}},
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
        "cli": ["--project", "{project}", "--json", "build"],
    },
    {
        "name": "studio_update",
        "description": "Build, install and run a local server readiness test. Publication is vetoed by default.",
        "inputSchema": {
            "type": "object", "additionalProperties": False, "required": ["project"],
            "properties": {"project": {"type": "string"}, "noPublish": {"type": "boolean", "default": True}},
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
        "cli": ["--project", "{project}", "--no-publish", "--json", "update"],
    },
    {
        "name": "studio_deploy_local",
        "description": "Install the last built package locally.",
        "inputSchema": {
            "type": "object", "additionalProperties": False, "required": ["project"],
            "properties": {"project": {"type": "string"}},
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
        "cli": ["--project", "{project}", "--json", "deploy"],
    },
    {
        "name": "studio_launch",
        "description": "Start the locally installed package and optionally the DayZ client.",
        "inputSchema": {
            "type": "object", "additionalProperties": False, "required": ["project"],
            "properties": {"project": {"type": "string"}},
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
        "cli": ["--project", "{project}", "--json", "launch"],
    },
    {
        "name": "studio_rollback",
        "description": "Restore the previous local installation.",
        "inputSchema": {
            "type": "object", "additionalProperties": False, "required": ["project"],
            "properties": {"project": {"type": "string"}},
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False},
        "cli": ["--project", "{project}", "--json", "rollback"],
    },
    {
        "name": "studio_publish_workshop",
        "description": "Publish the verified package. Requires explicit user approval; --no-publish is incompatible.",
        "inputSchema": {
            "type": "object", "additionalProperties": False, "required": ["project", "approval"],
            "properties": {"project": {"type": "string"},
                           "approval": {"type": "boolean", "const": True}},
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False},
        "cli": ["--project", "{project}", "--json", "publish"],
    },
    {
        "name": "studio_deploy_remote",
        "description": "Deploy the selected verified build to the configured Linux server.",
        "inputSchema": {
            "type": "object", "additionalProperties": False, "required": ["project"],
            "properties": {"project": {"type": "string"}, "buildId": {"type": "string"}},
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False},
        "cli": ["--project", "{project}", "--json", "remote"],
    },
    {
        "name": "studio_server",
        "description": "Read status or safely stop the local test server owned by this Studio.",
        "inputSchema": {
            "type": "object", "additionalProperties": False, "required": ["project", "operation"],
            "properties": {"project": {"type": "string"},
                           "operation": {"enum": ["status", "stop", "force-stop"]},
                           "confirm": {"type": "boolean", "default": False}},
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False},
        "cli": ["--project", "{project}", "--json", "server"],
    },
    {
        "name": "studio_logs",
        "description": "List or read operation logs. Read-only and bounded.",
        "inputSchema": {
            "type": "object", "additionalProperties": False, "required": ["project"],
            "properties": {"project": {"type": "string"}, "operation": {"type": "string"},
                           "tail": {"type": "integer", "minimum": 1, "maximum": 20000}},
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
        "cli": ["--project", "{project}", "--json", "logs"],
    },
    {
        "name": "studio_convert_textures",
        "description": "Convert 1-100 images to PAA or PAA to PNG.",
        "inputSchema": {
            "type": "object", "additionalProperties": False, "required": ["files"],
            "properties": {"project": {"type": "string"}, "files": {"type": "array", "items": {"type": "string"},
                           "minItems": 1, "maxItems": 100}, "output": {"type": "string"}},
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
        "cli": ["--json", "textures"],
    },
    {
        "name": "studio_export_model",
        "description": "Export a textured GLB to visual P3D LODs using Blender.",
        "inputSchema": {
            "type": "object", "additionalProperties": False, "required": ["path"],
            "properties": {"project": {"type": "string"}, "path": {"type": "string"}, "output": {"type": "string"}},
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
        "cli": ["--json", "model", "export"],
    },
    {
        "name": "studio_validate_model",
        "description": "Structurally validate a P3D model and report LODs, textures and issues.",
        "inputSchema": {
            "type": "object", "additionalProperties": False, "required": ["path"],
            "properties": {"project": {"type": "string"}, "path": {"type": "string"}},
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
        "cli": ["--json", "model", "validate"],
    },
]


def build_contract():
    commands = {}
    for name, data in COMMANDS.items():
        entry = {
            "summary": data["summary"],
            "capabilities": data["capabilities"],
            "requiresProject": data["requiresProject"],
            "mutates": data["mutates"],
            "flags": data.get("flags", {}),
        }
        if "aliases" in data:
            entry["aliases"] = data["aliases"]
        if "subcommands" in data:
            entry["subcommands"] = data["subcommands"]
        commands[name] = entry
    return {
        "$schema": CONTRACT_SCHEMA,
        "contractVersion": CONTRACT_VERSION,
        "studioVersion": STUDIO_VERSION,
        "product": PRODUCT,
        "globalFlags": GLOBAL_FLAGS,
        "commands": commands,
        "capabilities": [{"id": key, "description": value} for key, value in sorted(CAPABILITIES.items())],
        "errorCodes": code_catalog(),
        "exitCodes": EXIT_CODES,
        "jsonl": {
            "events": ["progress", "log", "result", "error"],
            "terminal": "Exactly one result or error event terminates a command.",
            "errorFields": ["errorCode", "stage", "file", "line", "severity", "suggestedAction", "message"],
        },
        "state": {
            "root": "%LOCALAPPDATA%\\DayZ Mod Studio",
            "projectState": "projects/<sha256(project)>",
            "operationReports": "operations/<timestamp>.json",
            "logs": "logs/<timestamp>.log",
        },
    }


def build_mcp_contract():
    return {
        "$schema": CONTRACT_SCHEMA,
        "contractVersion": CONTRACT_VERSION,
        "studioVersion": STUDIO_VERSION,
        "mcpProtocolVersion": MCP_PROTOCOL_VERSION,
        "server": {
            "name": "dayz-mod-studio",
            "version": STUDIO_VERSION,
            "transport": ["stdio"],
            "safety": {
                "defaultNoPublish": True,
                "publicationRequiresApproval": True,
                "destructiveTools": ["studio_rollback", "studio_deploy_remote", "studio_publish_workshop",
                                     "studio_server"],
            },
        },
        "tools": MCP_TOOLS,
    }


def write_contracts(directory):
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    cli = directory / "cli-v1.json"
    mcp = directory / "mcp-v1.json"
    cli.write_text(json.dumps(build_contract(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    mcp.write_text(json.dumps(build_mcp_contract(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return [str(cli), str(mcp)]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", metavar="DIR", help="Write cli-v1.json and mcp-v1.json")
    parser.add_argument("--mcp", action="store_true", help="Print the MCP manifest")
    args = parser.parse_args(argv)
    if args.write:
        for path in write_contracts(args.write):
            print(path)
        return 0
    print(json.dumps(build_mcp_contract() if args.mcp else build_contract(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
