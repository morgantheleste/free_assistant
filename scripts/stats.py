import re
import sqlite3
import statistics as st
from collections import Counter

conn = sqlite3.connect("data/prod_knowledge.sqlite3")

def lengths(rows):
    return [len(r) for r in rows if r]

# --- assistance ---
art = conn.execute("SELECT url, title, tags, content_without_url FROM assistance").fetchall()
contents = [a[3] or "" for a in art]
L = lengths(contents)
print("== assistance ==")
print("longueur (caractères) min/médiane/moy/max :",
      min(L), st.median(L), int(st.mean(L)), max(L))
print("> 2000 caractères :", sum(l > 2000 for l in L), "/", len(L))
print("contenus vides :", sum(1 for c in contents if not c.strip()))
print("avec balises HTML :", sum(bool(re.search(r"<[a-z/][^>]*>", c)) for c in contents))
print("titres en doublon :", len(art) - len({a[1].strip() for a in art}))
print("contenus en doublon :", len(contents) - len(set(contents)))

tags = Counter(t.strip() for a in art for t in (a[2] or "").split(",") if t.strip())
print("\nTop 20 tags assistance :")
for t, n in tags.most_common(20):
    print(f"  {n:4d}  {t}")

# --- rt ---
rt = conn.execute("SELECT id, question, answer, tags FROM rt").fetchall()
L = lengths([r[2] for r in rt])
print("\n== rt ==")
print("longueur réponse min/médiane/moy/max :", min(L), st.median(L), int(st.mean(L)), max(L))
codes = [re.search(r"RT\d+", r[1] or "") for r in rt]
print("questions avec code RTxxx :", sum(bool(c) for c in codes), "/", len(rt))
tags = Counter(t.strip() for r in rt for t in (r[3] or "").split(",") if t.strip())
print("Tags rt :", tags.most_common(15))
print("\nExemple complet de réponse type :\n")
print(rt[0][2])
print("\nExemple d'article (début) :\n")
print(art[0][3][:800])