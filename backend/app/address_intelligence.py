"""Grok-first delivery-address extraction with a local Ollama fallback."""
from __future__ import annotations

import json
import os
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/address-intelligence", tags=["Address intelligence"])

GROK_API_KEY = os.getenv("XAI_API_KEY") or os.getenv("GROK_API_KEY")
GROK_MODEL = os.getenv("GROK_MODEL", "grok-4.7")
GROK_BASE_URL = os.getenv("GROK_BASE_URL", "https://api.x.ai/v1").rstrip("/")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:1.5b")


class AddressRequest(BaseModel):
    address: str = Field(min_length=5, max_length=1200)


class ParsedAddress(BaseModel):
    society: str = ""
    block: str = ""
    tower: str = ""
    floor: str = ""
    flat: str = ""
    landmark: str = ""
    locality: str = ""
    city: str = ""
    pincode: str = ""
    confidence: int = Field(ge=0, le=100)
    needs_confirmation: bool


class ParseResponse(BaseModel):
    fields: ParsedAddress
    model: str
    source: Literal["grok", "ollama"]


ADDRESS_SCHEMA = ParsedAddress.model_json_schema()
SYSTEM_PROMPT = """Extract delivery address details into the provided JSON object. Only copy facts explicitly present in the address; do not guess or hallucinate. Keep Indian address values as written, including Hinglish/transliterated text. Use empty strings for missing values. Return exactly these keys: society, block, tower, floor, flat, landmark, locality, city, pincode, confidence, needs_confirmation. confidence is an integer from 0-100 based on how many requested details are explicit and unambiguous. needs_confirmation must be true if society, flat, city, or location details are missing or ambiguous."""


async def _parse_with_grok(address: str) -> ParsedAddress:
    if not GROK_API_KEY:
        raise RuntimeError("Grok API key is not configured")

    async with httpx.AsyncClient(timeout=httpx.Timeout(35.0, connect=5.0)) as client:
        response = await client.post(
            f"{GROK_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {GROK_API_KEY}"},
            json={
                "model": GROK_MODEL,
                "temperature": 0,
                "max_tokens": 350,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": address},
                ],
            },
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
    if not isinstance(content, str):
        raise ValueError("Grok returned no JSON text")
    return ParsedAddress.model_validate(json.loads(content))


async def _parse_with_ollama(address: str) -> ParsedAddress:
    async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=3.0)) as client:
        response = await client.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": OLLAMA_MODEL,
                "stream": False,
                "format": ADDRESS_SCHEMA,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": address},
                ],
                "options": {"temperature": 0.1, "num_predict": 300},
            },
        )
        response.raise_for_status()
        content = response.json()["message"]["content"]
    return ParsedAddress.model_validate(json.loads(content))


async def _ollama_status() -> tuple[bool, bool]:
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(f"{OLLAMA_URL}/api/tags")
            response.raise_for_status()
        models = [item.get("name", "") for item in response.json().get("models", [])]
        installed = any(name == OLLAMA_MODEL or name.startswith(f"{OLLAMA_MODEL}:") for name in models)
        return True, installed
    except (httpx.HTTPError, ValueError):
        return False, False


@router.get("/status")
async def model_status():
    ollama_available, ollama_installed = await _ollama_status()
    return {
        "available": bool(GROK_API_KEY) or (ollama_available and ollama_installed),
        "primary": "grok" if GROK_API_KEY else "ollama",
        "model": GROK_MODEL if GROK_API_KEY else OLLAMA_MODEL,
        "grok_configured": bool(GROK_API_KEY),
        "ollama_available": ollama_available,
        "ollama_installed": ollama_installed,
        # Keep these aliases for clients from the local-only integration.
        "installed": bool(GROK_API_KEY) or ollama_installed,
    }


@router.post("/parse", response_model=ParseResponse)
async def parse_delivery_address(request: AddressRequest):
    address = request.address.strip()
    grok_error: Exception | None = None

    if GROK_API_KEY:
        try:
            parsed = await _parse_with_grok(address)
            return ParseResponse(fields=parsed, model=GROK_MODEL, source="grok")
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            # Network, API, or malformed-output failures all use the local fallback.
            grok_error = exc

    try:
        parsed = await _parse_with_ollama(address)
        return ParseResponse(fields=parsed, model=OLLAMA_MODEL, source="ollama")
    except httpx.ConnectError as exc:
        if GROK_API_KEY:
            detail = "Grok could not be reached and the Ollama fallback is not running. Start Ollama or check the Grok API configuration."
        else:
            detail = f"No Grok API key is configured and Ollama is not running at {OLLAMA_URL}. Configure XAI_API_KEY or start Ollama."
        raise HTTPException(status_code=503, detail=detail) from (grok_error or exc)
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Address parsing timed out for both available providers. Retry the parse.") from exc
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Neither Grok nor the Ollama fallback returned valid structured address fields. Check provider configuration and model availability.") from exc
