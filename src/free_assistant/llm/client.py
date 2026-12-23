"""Accès au LLM local, derrière une interface remplaçable.

Deux tâches courtes plutôt qu'une longue, car un petit modèle se perd dans une consigne qui
mélange orientation et rédaction :
- `choose` : choisir un code dans une liste fermée (imposée par le schéma JSON) ;
- `answer` : rédiger une réponse à partir des documents fournis.
Le LLM n'exécute rien et n'avance pas dans les arbres.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from collections.abc import Sequence
from http.client import HTTPException
from typing import Any, Protocol

from pydantic import BaseModel

DEFAULT_MODEL = "qwen2.5:3b"
DEFAULT_HOST = "http://localhost:11434"
TIMEOUT = 90.0  # secondes ; le premier appel charge le modèle en mémoire
MODEL_ENV = "FREE_ASSISTANT_MODEL"


class Answer(BaseModel):
    """Réponse rédigée et documents utilisés. Sources d'abord : l'ordre guide la génération."""

    source_ids: list[str]
    answer: str | None


class LLMError(Exception):
    """Le LLM n'a pas fourni de décision exploitable."""


class LLMClient(Protocol):
    name: str

    def choose(self, instructions: str, request: str, options: Sequence[str]) -> str:
        """Choisit une des options ; lève LLMError en cas d'échec."""
        ...

    def answer(self, request: str, documents: str, ids: Sequence[str]) -> Answer:
        """Répond d'après les documents ; lève LLMError en cas d'échec."""
        ...


ANSWER_PROMPT = """Tu aides un conseiller du support Free pendant un appel.
Dans `source_ids`, mets les identifiants des documents qui répondent vraiment à sa demande
(3 au maximum, liste vide si aucun ne convient).
Dans `answer`, écris au conseiller, en 1 à 3 phrases, les étapes concrètes lues dans ces documents,
sans nommer les documents ni renvoyer vers eux. Parle de « l'abonné », pas de « vous ».
Si l'information demandée n'y figure pas (un prix, par exemple), laisse `source_ids` vide et mets
null : n'invente jamais une procédure, un prix ou un délai."""


class OllamaClient:
    """Modèle local servi par Ollama : ni clé, ni coût, et rien ne sort de la machine."""

    def __init__(self, model: str | None = None, host: str | None = None) -> None:
        self.name = model or os.environ.get(MODEL_ENV) or DEFAULT_MODEL
        host = host or os.environ.get("OLLAMA_HOST") or DEFAULT_HOST
        self._url = (host if "://" in host else f"http://{host}").rstrip("/")

    def _call(self, path: str, payload: dict[str, Any] | None, timeout: float) -> dict[str, Any]:
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self._url + path, data=data, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)

    def installed(self) -> bool:
        """Le modèle est-il téléchargé ? (lève OSError si Ollama ne répond pas)"""
        wanted = self.name if ":" in self.name else f"{self.name}:latest"
        return any(m["name"] == wanted for m in self._call("/api/tags", None, 2)["models"])

    def _generate(self, system: str, user: str, schema: dict[str, Any], tokens: int) -> str:
        payload = {
            "model": self.name,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "format": schema,
            "stream": False,
            "keep_alive": "30m",  # évite de recharger le modèle entre deux demandes
            # Même num_ctx partout : le changer ferait recharger le modèle à chaque appel.
            "options": {"temperature": 0, "num_ctx": 8192, "num_predict": tokens},
        }
        try:
            return self._call("/api/chat", payload, TIMEOUT)["message"]["content"]
        except (OSError, HTTPException, ValueError, KeyError) as exc:
            raise LLMError(type(exc).__name__) from exc

    def choose(self, instructions: str, request: str, options: Sequence[str]) -> str:
        schema = {
            "type": "object",
            "properties": {"code": {"type": "string", "enum": list(options)}},
            "required": ["code"],
        }
        raw = self._generate(instructions, f"Demande : {request}", schema, 60)
        try:
            code = json.loads(raw)["code"]
        except (ValueError, KeyError, TypeError) as exc:
            raise LLMError("réponse illisible") from exc
        if code not in options:
            raise LLMError(f"code inconnu : {code}")
        return code

    def answer(self, request: str, documents: str, ids: Sequence[str]) -> Answer:
        schema = Answer.model_json_schema()
        schema["properties"]["source_ids"]["items"] = {"type": "string", "enum": list(ids)}
        user = f"Documents :\n{documents}\n\nDemande : {request}"
        try:
            return Answer.model_validate_json(self._generate(ANSWER_PROMPT, user, schema, 400))
        except ValueError as exc:  # JSON tronqué ou non conforme
            raise LLMError("réponse illisible") from exc


def default_client() -> LLMClient | None:
    """Client Ollama s'il répond et que le modèle est installé, sinon None (mode hors ligne).

    FREE_ASSISTANT_MODEL=none désactive le LLM volontairement.
    """
    client = OllamaClient()
    if client.name == "none":
        return None
    try:
        if client.installed():
            return client
        reason = f"modèle absent, lancez : ollama pull {client.name}"
    except (OSError, HTTPException, ValueError, KeyError):
        reason = "Ollama ne répond pas"
    print(f"[LLM désactivé : {reason}] Règles et recherche BM25 utilisées.", file=sys.stderr)
    return None
