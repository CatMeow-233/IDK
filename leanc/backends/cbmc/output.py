from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from leanc.backends.counterexample.names import without_inserted_names

PROPERTY_VIOLATED = "FAILURE"
PROPERTY_HOLDS = "SUCCESS"
JSON_MESSAGE_SEPARATORS = " \t\r\n,"
PROGRAM_NAME_PREFIX = "CBMC "
MESSAGE_TYPE_KEY = "messageType"
MESSAGE_TEXT_KEY = "messageText"
ERROR_MESSAGE_TYPE = "ERROR"
MAX_LISTED_ERRORS = 3
JSON_KIND_NAMES = {dict: "object", list: "list"}
CBMC_JSON = json.JSONDecoder(strict=False)
CUT_TEST_SUITE_RE = re.compile(r'\{\s*"tests":\s*\[')

_VERSION_LINE_RE = re.compile(r"^CBMC version (?P<ver>\S+(?: \([^)]*\))?)\s+(?P<plat>.+)$")


def _skip_separators(text: str, position: int) -> int:
    while position < len(text) and text[position] in JSON_MESSAGE_SEPARATORS:
        position += 1
    return position


def _complete_items(text: str, position: int) -> tuple[list[dict], int]:
    items: list[dict] = []
    while True:
        position = _skip_separators(text, position)
        if position >= len(text) or text[position] == "]":
            return items, position
        try:
            item, position = CBMC_JSON.raw_decode(text, position)
        except ValueError:
            return items, position
        if isinstance(item, dict):
            items.append(item)


def _salvage_complete_messages(text: str) -> list[dict]:
    array_start = text.find("[")
    if array_start < 0:
        return []
    messages, end = _complete_items(text, array_start + 1)
    cut_suite = CUT_TEST_SUITE_RE.match(text, end)
    if cut_suite is not None:
        messages.append({"tests": _complete_items(text, cut_suite.end())[0]})
    return messages


def parse_cbmc_json(text: str) -> tuple[list[dict], str | None]:
    stripped = (text or "").strip()
    if not stripped:
        return [], "empty output"
    try:
        data = CBMC_JSON.decode(stripped)
    except json.JSONDecodeError as exc:
        return _salvage_complete_messages(stripped), f"invalid JSON ({exc.msg} at line {exc.lineno} column {exc.colno})"
    if isinstance(data, dict):
        return [data], "unexpected JSON: top level is an object, not an array"
    if not isinstance(data, list):
        return [], f"unexpected JSON: top level is {type(data).__name__}"
    return [message for message in data if isinstance(message, dict)], None


def only_message_value(stdout: str, key: str, kind: type, what: str) -> Any:
    try:
        messages = CBMC_JSON.decode(stdout)
    except json.JSONDecodeError as exc:
        return f"{what} is not valid JSON ({exc.msg} at offset {exc.pos})"
    if not isinstance(messages, list):
        return f"{what} output is not a JSON list"
    fields = [message for message in messages if isinstance(message, dict)]
    errors = [message.get(MESSAGE_TEXT_KEY) for message in fields if message.get(MESSAGE_TYPE_KEY) == ERROR_MESSAGE_TYPE]
    if errors:
        return f"{what} run reported errors: {errors[:MAX_LISTED_ERRORS]}"
    values = [message[key] for message in fields if key in message]
    if len(values) != 1 or not isinstance(values[0], kind):
        return f"expected one {key} {JSON_KIND_NAMES[kind]}, found {len(values)}"
    return values[0]


@dataclass
class CbmcOutput:
    messages: list[dict] = field(default_factory=list)
    parse_error: str | None = None
    results: list[dict] | None = None
    goals: list[dict] | None = None
    tests: list[dict] = field(default_factory=list)
    cprover_status: str | None = None
    program: str | None = None
    platform: str | None = None
    errors: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)

    def error_texts(self) -> list[str]:
        return [str(m.get("messageText", "")).strip() for m in self.errors if str(m.get("messageText", "")).strip()]


def _record_text_message(output: CbmcOutput, message: dict) -> None:
    message_type = message.get("messageType")
    if message_type == "ERROR":
        output.errors.append(message)
    elif message_type == "WARNING":
        output.warnings.append(message)
    elif output.platform is None:
        version_line = _VERSION_LINE_RE.match(str(message["messageText"]).strip())
        if version_line:
            output.platform = version_line.group("plat")


def _readable(result: dict) -> dict:
    description = result.get("description")
    return {**result, "description": without_inserted_names(description)} if isinstance(description, str) else result


def interpret_output(text: str) -> CbmcOutput:
    messages, error = parse_cbmc_json(text)
    output = CbmcOutput(messages=messages, parse_error=error)
    for message in messages:
        if "result" in message and isinstance(message["result"], list):
            output.results = [_readable(result) for result in message["result"] if isinstance(result, dict)]
        elif "goals" in message and isinstance(message["goals"], list):
            output.goals = [goal for goal in message["goals"] if isinstance(goal, dict)]
        elif "tests" in message and isinstance(message["tests"], list):
            output.tests = [test for test in message["tests"] if isinstance(test, dict)]
        elif "cProverStatus" in message:
            output.cprover_status = str(message["cProverStatus"])
        elif "program" in message:
            output.program = str(message["program"])
        elif "messageText" in message:
            _record_text_message(output, message)
    return output


def program_version(program: str | None) -> str | None:
    if not program:
        return None
    return program.removeprefix(PROGRAM_NAME_PREFIX).strip() if program.startswith(PROGRAM_NAME_PREFIX) else program
