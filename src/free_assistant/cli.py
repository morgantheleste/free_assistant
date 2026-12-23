"""Interface en ligne de commande de l'assistant."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from free_assistant.agent import Assistant
from free_assistant.llm.client import default_client


def _show(console: Console, lines: list[str]) -> None:
    if lines:
        console.print(Panel(Text("\n".join(lines)), border_style="cyan"))


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Assistant en ligne de commande pour conseillers support.")
    parser.add_argument("--sub", help="identifiant de l'abonné (ex. S-FIX-001)")
    args = parser.parse_args(argv)

    console = Console()
    assistant = Assistant.from_files(default_client())
    _show(console, assistant.start(args.sub))
    while True:
        try:
            text = console.input("[bold cyan]conseiller>[/] ")
        except (EOFError, KeyboardInterrupt):
            break
        if text.strip().lower() in {"/quit", "/q", "quitter"}:
            break
        with console.status("Recherche…"):
            lines = assistant.handle(text)
        _show(console, lines)
    console.print("Au revoir.")
