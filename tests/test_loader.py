from free_assistant.knowledge.loader import clean_text, parse_rt_title, parse_tags


def test_clean_text_normalise_apostrophes_et_espaces():
    assert clean_text("  l\u2019abonné   est  là \n\n\n\nok ") == "l'abonné est là\n\nok"


def test_parse_rt_title_extrait_code_et_titre():
    code, title = parse_rt_title("📝 RT101 - Désactiver la Wi-Fi du Player TV Free 4K")
    assert code == "RT101"
    assert title == "Désactiver la Wi-Fi du Player TV Free 4K"


def test_parse_rt_title_sans_code():
    code, title = parse_rt_title("📝 Message d'accueil")
    assert code is None
    assert title == "Message d'accueil"


def test_parse_tags_sans_doublons():
    assert parse_tags("Fixe, Télévision, Fixe, ") == ("Fixe", "Télévision")

def test_parse_rt_title_gere_les_prefixes_et_les_etiquettes():
    assert parse_rt_title("RT - Crystal refus fibre") == (None, "Crystal refus fibre")
    assert parse_rt_title("RT Bienvenue sur Free Proxi") == (None, "Bienvenue sur Free Proxi")
    assert parse_rt_title("[Mobile] Régler une facture impayée") == (
        None,
        "Régler une facture impayée (Mobile)",
    )
    assert parse_rt_title("[FTC] Migration refus abonné") == (None, "Migration refus abonné (FTC)")
    assert parse_rt_title("RTC info") == (None, "RTC info")