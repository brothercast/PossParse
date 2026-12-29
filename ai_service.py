# ai_service.py
import os
import json
import logging
import asyncio
import re
from contextvars import ContextVar
from google import genai
from google.genai import types
from google.genai.types import HarmCategory, HarmBlockThreshold
from PIL import Image
from io import BytesIO
from dotenv import load_dotenv
from flask import current_app

from ce_nodes import get_valid_node_types

# --- Configuration & Initialization ---
load_dotenv()

def sanitize_filename(filename: str) -> str:
    """Sanitizes a string to be a valid filename."""
    return re.sub(r'[^a-zA-Z0-9_.-]', '_', filename)

google_gemini_api_key = os.environ.get("GOOGLE_GEMINI_API")
gemini_model_name = os.getenv("GEMINI_MODEL_NAME")
gemini_thinking_model_name = os.getenv("GEMINI_THINKING_MODEL_NAME")
gemini_image_model_name = os.getenv("GEMINI_IMAGE_MODEL_NAME")

SAFETY_SETTINGS = [
    types.SafetySetting(category=category, threshold=HarmBlockThreshold.BLOCK_ONLY_HIGH)
    for category in (
        HarmCategory.HARM_CATEGORY_HARASSMENT,
        HarmCategory.HARM_CATEGORY_HATE_SPEECH,
        HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
        HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
    )
]


class AIResponseError(ValueError):
    """The model answered, but not with the JSON we asked for."""


def _logger(logger=None):
    if logger is not None:
        return logger
    try:
        return current_app.logger
    except RuntimeError:
        return logging.getLogger(__name__)


# --- ContextVar for Request-Scoped Client ---
# Each async Flask view runs in its own event loop, so the client (and the
# HTTP session it owns) is created per request and closed on teardown.
_gemini_client_context: ContextVar = ContextVar('gemini_client', default=None)

def get_gemini_client():
    client = _gemini_client_context.get()
    if client is None:
        if not google_gemini_api_key:
            raise ConnectionError("Google Gemini API key is not configured (GOOGLE_GEMINI_API).")
        client = genai.Client(api_key=google_gemini_api_key)
        _gemini_client_context.set(client)
    return client

async def cleanup_gemini_client():
    client = _gemini_client_context.get()
    if client is not None and hasattr(client, 'aio'):
        try:
            if hasattr(client.aio, '_api_client') and hasattr(client.aio._api_client, '_aiohttp_session'):
                session = client.aio._api_client._aiohttp_session
                if session and not session.closed:
                    await session.close()
        except Exception as e:
            logging.getLogger(__name__).warning(f"Error closing Gemini client session: {e}")
        finally:
            _gemini_client_context.set(None)


# --- JSON helpers ---

def extract_json_text(raw: str) -> str:
    """
    Returns the JSON portion of a model reply: the contents of a ```json fence
    if there is one, otherwise the outermost {...} or [...] span.
    """
    if not raw:
        return ""
    match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", raw)
    if match:
        return match.group(1).strip()
    starts = [i for i in (raw.find('['), raw.find('{')) if i != -1]
    if not starts:
        return raw.strip()
    start = min(starts)
    end = raw.rfind(']' if raw[start] == '[' else '}')
    if end > start:
        return raw[start:end + 1].strip()
    return raw.strip()


def parse_json_response(raw: str):
    """Parses a model reply as JSON, raising AIResponseError if it is not."""
    text = extract_json_text(raw)
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError) as e:
        preview = (raw or '')[:200].replace('\n', ' ')
        raise AIResponseError(f"Model did not return valid JSON ({e}). Reply began: {preview!r}") from e


# --- Core AI Functions ---

def _build_config(generation_config=None, system_instruction=None, temperature=None, json_mode=False):
    """Normalizes a dict / GenerateContentConfig / None into a GenerateContentConfig."""
    if isinstance(generation_config, types.GenerateContentConfig):
        params = generation_config.model_dump(exclude_none=True)
    else:
        params = dict(generation_config or {})
    params.setdefault('safety_settings', SAFETY_SETTINGS)
    params.setdefault('max_output_tokens', 8192)
    params.setdefault('top_p', 0.95)
    params.setdefault('top_k', 40)
    if temperature is not None:
        params.setdefault('temperature', temperature)
    if json_mode:
        params.setdefault('response_mime_type', 'application/json')
    if system_instruction:
        existing = params.get('system_instruction')
        params['system_instruction'] = f"{existing}\n\n{system_instruction}" if existing else system_instruction
    return types.GenerateContentConfig(**params)


async def send_request_to_gemini(messages, generation_config=None, model=None, logger=None):
    logger = _logger(logger)
    client = get_gemini_client()
    model_to_use = model or gemini_model_name
    contents = []
    for message in messages:
        if isinstance(message, dict) and 'role' in message and 'content' in message:
            role = 'model' if message['role'] in ['assistant', 'model'] else 'user'
            contents.append(types.Content(role=role, parts=[types.Part(text=message['content'])]))
        else:
            logger.warning(f"Invalid message format: {message}. Skipping this message.")

    if not isinstance(generation_config, types.GenerateContentConfig):
        generation_config = _build_config(generation_config)

    response = await client.aio.models.generate_content(
        model=model_to_use,
        contents=contents,
        config=generation_config
    )
    text = response.text
    if text is None:
        raise AIResponseError("Gemini returned no text (the response may have been blocked or empty).")
    return text


async def generate_chat_response(messages, role, task, model=None, temperature=0.75, retries=3,
                                 backoff_factor=2, logger=None, generation_config=None,
                                 system_instruction=None, raw=False, json_mode=None):
    """
    Sends a conversation to Gemini and returns the reply text.

    - System guidance (messages with role 'system', and `system_instruction`)
      is sent as the model's system instruction, not as a user turn.
    - By default the reply is assumed to be JSON: JSON output mode is requested
      and only the JSON portion of the reply is returned (parse it with
      `parse_json_response`). Pass raw=True for conversational replies.
    """
    logger = _logger(logger)

    system_parts = [system_instruction] if system_instruction else []
    chat_messages = []
    for msg in messages:
        if msg.get('role') == 'system':
            system_parts.append(msg.get('content', ''))
        else:
            chat_messages.append(msg)

    if json_mode is None:
        json_mode = not raw
    config = _build_config(
        generation_config,
        system_instruction="\n\n".join(p for p in system_parts if p) or None,
        temperature=temperature,
        json_mode=json_mode,
    )
    model_to_use = model or gemini_thinking_model_name or gemini_model_name

    last_exception = None
    for retry_attempt in range(retries):
        try:
            logger.debug(f"Sending request to Gemini (attempt {retry_attempt + 1}) for task '{task}'")
            raw_response = await send_request_to_gemini(chat_messages, config, model_to_use, logger)
            return raw_response if raw else extract_json_text(raw_response)
        except Exception as e:
            last_exception = e
            if retry_attempt < retries - 1:
                sleep_time = backoff_factor ** (retry_attempt + 1)
                logger.warning(f"Gemini error on task '{task}': {e}. Retrying in {sleep_time}s.")
                await asyncio.sleep(sleep_time)
            else:
                logger.error(f"Gemini error on task '{task}': {e}. All retries exhausted.")
    raise last_exception


async def generate_json(prompt, task, system_instruction=None, temperature=0.75, model=None, logger=None):
    """One-shot prompt that must come back as JSON. Returns the parsed object."""
    reply = await generate_chat_response(
        [{"role": "user", "content": prompt}], "user", task,
        model=model, temperature=temperature, logger=logger,
        system_instruction=system_instruction,
    )
    return parse_json_response(reply)


async def generate_chat_response_with_node_types(messages, role, task, temperature=0.75, retries=3, backoff_factor=2, logger=None):
    node_types_str = ', '.join(get_valid_node_types())
    system_instruction = f"Respond with valid JSON only. Valid Node Types: {node_types_str}."
    return await generate_chat_response(messages, role, task, temperature=temperature, retries=retries,
                                        backoff_factor=backoff_factor, logger=logger,
                                        system_instruction=system_instruction)


async def get_grounded_data(query, ce_type):
    """Search-grounded research. Returns parsed JSON, or None if nothing usable came back."""
    logger = _logger()
    try:
        client = get_gemini_client()
        contents = [types.Content(role="user", parts=[types.Part.from_text(text=query)])]
        # Tools belong in the config. (JSON output mode can't be combined with
        # search grounding, so the reply is parsed leniently instead.)
        config = types.GenerateContentConfig(
            temperature=0.4, top_p=0.95, top_k=40, max_output_tokens=8192,
            tools=[types.Tool(google_search=types.GoogleSearch())],
            system_instruction="Answer with a single JSON object and nothing else.",
        )
        response = await client.aio.models.generate_content(
            model=gemini_thinking_model_name or gemini_model_name,
            contents=contents,
            config=config
        )
        if not response or not response.text:
            logger.warning("Grounded Gemini response had no text.")
            return None
        return parse_json_response(response.text)
    except Exception as e:
        logger.error(f"Error in get_grounded_data: {e}", exc_info=True)
        return None


async def generate_image(prompt: str, ssol_id: str):
    logger = _logger()
    try:
        client = get_gemini_client()
        generation_config = types.GenerateContentConfig(
            response_modalities=["TEXT", "IMAGE"]
        )
        response = await client.aio.models.generate_content(
            model=gemini_image_model_name,
            contents=prompt,
            config=generation_config
        )

        image_part = None
        for candidate in response.candidates or []:
            for part in candidate.content.parts:
                if part.inline_data is not None and part.inline_data.mime_type.startswith('image/'):
                    image_part = part
                    break
            if image_part:
                break

        if not image_part:
            raise ValueError("No image data found in Gemini response")

        image = Image.open(BytesIO(image_part.inline_data.data))
        sanitized_filename = sanitize_filename(f"ssol_image_{ssol_id}.png")
        image_folder = os.path.join(current_app.static_folder, 'images')
        os.makedirs(image_folder, exist_ok=True)
        image.save(os.path.join(image_folder, sanitized_filename))
        web_path = f"images/{sanitized_filename}"
        logger.info(f"Image for SSOL {ssol_id} saved to: {web_path}")
        return web_path
    except Exception as e:
        logger.error(f"Error in generate_image for SSOL {ssol_id}: {e}", exc_info=True)
        raise


# --- Bicameral Governance ---

def _physics_lines(system_data: dict) -> str:
    lines = []
    for key, value in (system_data or {}).items():
        if key.startswith('_') or key in ('domain_icon', 'raw_summary', 'logic_nodes') or not value:
            continue
        lines.append(f"- {key}: {value}")
    return "\n".join(lines) or "- (none configured)"


async def generate_governance_report(ssol_context: dict, failing_criteria: list = None,
                                     node_text: str = '', roadmap: list = None):
    """
    Runs the Bicameral Governance Check:
    1. Ombud: constraint checking against the charter and the project's own physics.
    2. Advocate: proposes a resolution and predicts its impact.

    Raises if the Ombud cannot produce a verdict, so a failed check is never
    presented as a result. If only the Advocate fails, the Ombud's verdict is
    still returned with the Advocate marked unavailable.
    """
    from system_nodes import SAFETY_PROTOCOL
    logger = _logger()

    title = ssol_context.get('title') or 'Untitled project'
    system_data = ssol_context.get('system_data') or {}
    physics = _physics_lines(system_data)

    criteria_lines = []
    for c in failing_criteria or []:
        if not isinstance(c, dict):
            continue
        # Criteria arrive as {id, status, data: {label, target, ...}}
        detail = c.get('data') if isinstance(c.get('data'), dict) else {k: v for k, v in c.items() if k not in ('id', 'status')}
        criteria_lines.append(f"- ID: {c.get('id')} | Status: {c.get('status')} | {json.dumps(detail, ensure_ascii=False)}")
    criteria_context = "COMPROMISED CRITERIA:\n" + ("\n".join(criteria_lines) if criteria_lines else "(none reported)")

    node_context = f"NODE UNDER REVIEW: {node_text}\n" if node_text else ""
    roadmap_context = ""
    if roadmap:
        roadmap_context = "ROADMAP CONDITIONS:\n" + "\n".join(f"- {line}" for line in roadmap[:40]) + "\n"

    ombud_prompt = f"""PROJECT: '{title}'

SYSTEM PHYSICS (the project's own stated constraints):
{physics}

CHARTER:
{SAFETY_PROTOCOL}

{node_context}{roadmap_context}
{criteria_context}

TASK:
1. Assess the severity of the compromised criteria and the project state.
2. Check the node and roadmap against every System Physics constraint above, including any DIRECTIVE or AVOIDANCE, and against the Charter.
3. State whether there is a constraint or Charter violation, and which one.

OUTPUT JSON: {{ "status": "Stable" | "Risk" | "Violation", "message": "Short, direct assessment naming the specific constraint at issue." }}"""

    advocate_prompt = f"""PROJECT: '{title}'

SYSTEM PHYSICS:
{physics}

{node_context}
{criteria_context}

TASK: Node integrity is compromised by failing or blocked criteria.
1. Propose a specific, actionable resolution (for example reallocating resources, re-sequencing work, or adjusting a target).
2. Provide an 'Impact Measurement': how the change affects the overall project and its parent conditions.
3. If the resolution changes what a criterion measures or requires, give the revised criterion in "state_updates". Change the criterion's definition (label, target, operator, unit, condition), never its status: a criterion is only met when the work is done.

OUTPUT JSON: {{
    "resolution": "Actionable proposal...",
    "impact_measurement": "Analysis of downstream/upstream effects...",
    "state_updates": [
        {{"target_id": "<exact ID from the criteria list>", "updated_data": {{"label": "...", "target": "..."}}}}
    ]
}}"""

    ombud_res, advocate_res = await asyncio.gather(
        generate_json(ombud_prompt, "ombud", temperature=0.2,
                      system_instruction="You are the Ombud: the impartial guardian of constraints. You have no stake in the project succeeding."),
        generate_json(advocate_prompt, "advocate", temperature=0.7,
                      system_instruction="You are the Advocate: the strategic synthesizer who proposes ways forward."),
        return_exceptions=True,
    )

    if isinstance(ombud_res, Exception):
        logger.error(f"Ombud check failed: {ombud_res}")
        raise ombud_res
    if not isinstance(ombud_res, dict):
        raise AIResponseError("Ombud returned an unexpected structure.")

    if isinstance(advocate_res, Exception) or not isinstance(advocate_res, dict):
        logger.error(f"Advocate proposal failed: {advocate_res}")
        advocate_res = {
            "unavailable": True,
            "resolution": "The Advocate could not produce a proposal for this check.",
            "impact_measurement": "Not assessed.",
            "state_updates": [],
        }

    return {"ombud": ombud_res, "advocate": advocate_res}
