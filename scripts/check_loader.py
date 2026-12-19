from free_assistant.knowledge.loader import load_articles, load_standard_replies

articles = load_articles()
replies = load_standard_replies()
print(f"{len(articles)} articles après nettoyage (sur 1301)")
print(f"{len(replies)} réponses types")

sans_code = [r for r in replies if r.code is None]
print(f"\n{len(sans_code)} réponses types sans code RTxxx. Exemples :")
for r in sans_code[:15]:
    print("  -", r.title[:90])

print("\nExemple d'article fusionné :")
multi = next((a for a in articles if len(a.urls) > 1), None)
print(multi)