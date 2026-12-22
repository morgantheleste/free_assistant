"""Parcourt un arbre de diagnostic dans le terminal.

    uv run python scripts/demo_flow.py diag_fixed_001 S-FIX-001
"""

import sys

from free_assistant.flows.engine import FlowSession, StepReport, parse_answer
from free_assistant.flows.loader import load_diagnoses
from free_assistant.flows.references import load_sr_mapping
from free_assistant.knowledge.loader import load_standard_replies
from free_assistant.tools.registry import build_registry


def show(report: StepReport) -> None:
    for result in report.tool_results:
        if result.needs_confirmation:
            print(f"  [outil {result.tool}] à confirmer")
        elif result.ok:
            print(f"  [outil {result.tool}] {result.data}")
        else:
            print(f"  [outil {result.tool}] ERREUR : {result.error}")
    for note in report.notes:
        print(f"  Consigne : {note}")
    for ref in report.references:
        if not ref.replies:
            print(f"  Réponse type {ref.ref} : aucune équivalente dans la base")
        for reply in ref.replies:
            print(f"  Réponse type à proposer : [{reply.code or reply.id}] {reply.title}")
    if report.expected_evidence:
        print("  À observer : " + " ; ".join(report.expected_evidence))


def main() -> None:
    diagnoses = {d.id: d for d in load_diagnoses()}
    diag_id = sys.argv[1] if len(sys.argv) > 1 else "diag_fixed_001"
    subscriber = sys.argv[2] if len(sys.argv) > 2 else "S-FIX-001"
    if diag_id not in diagnoses:
        sys.exit(f"Arbre inconnu : {diag_id}. Disponibles : {', '.join(diagnoses)}")

    session = FlowSession(
        diagnoses[diag_id], build_registry(), subscriber, load_sr_mapping(), load_standard_replies()
    )
    print(f"Arbre : {session.diagnosis.title}   (abonné {subscriber})")
    print("Réponds oui ou non. 'retour' revient en arrière, 'quitter' arrête.")

    while True:
        while session.pending:
            tool, params = session.pending[0]
            if parse_answer(input(f"\nExécuter l'action {tool} {params} ? (oui/non) ")) == "yes":
                result = session.confirm(tool)
                print("  ->", result.data if result.ok else f"ERREUR : {result.error}")
            else:
                session.decline(tool)
                print("  -> action abandonnée")

        if session.finished:
            print(f"\nConclusion : {session.outcome.summary}")
            for hint in session.outcome.resolution_hints:
                print(f"  - {hint}")
            return

        text = input(f"\n{session.current_node.question}\n> ").strip()
        if text.lower() in {"quitter", "quit", "q"}:
            return
        if text.lower() == "retour":
            print("  (retour en arrière)" if session.back() else "  (rien à annuler)")
            continue
        answer = parse_answer(text)
        if answer is None:
            print("  Je n'ai pas compris : réponds par oui ou non.")
            continue
        show(session.answer(answer))


if __name__ == "__main__":
    try:
        main()
    except EOFError:
        print("\n(fin de la saisie)")
