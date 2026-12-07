from rdflib import Graph, Literal

g = Graph()

g.parse("semantic/ontology/ontology.ttl", format="turtle")
g.parse("semantic/data/data.ttl", format="turtle")

with open("semantic/queries/check_permission.rq", encoding="utf-8") as file:
    query = file.read()

results = g.query(query)

print("\n--- PERMISSIONS DES UTILISATRICES ---")

for row in results:
    print(f"Role : {row.role}")
    print(f"Categorie : {row.category}")
    print(f"Article : {row.label}")
    print("-------------------------")

# Test de refus d'accès
with open("semantic/queries/test_access.rq", encoding="utf-8") as file:
    query = file.read()

result = g.query(query)

print("\n--- TEST REFUS D'ACCES ---")
print("Infirmière standard autorisée à demander le médicament :", result.askAnswer)


# Test de recherche dynamique par synonymes
with open("semantic/queries/find_item.rq", encoding="utf-8") as file:
    query = file.read()

search_terms = ["pansements", "gants", "seringues"]

print("\n--- TEST RECHERCHE DYNAMIQUE ---")

for term in search_terms:
    print(f"\nRecherche : {term}")

    results = g.query(
        query,
        initBindings={"searchTerm": Literal(term)}
    )

    found = False

    for row in results:
        found = True
        print("Article :", row.label)
        print("Identifiant :", row.item)
        print("Quantité disponible :", row.quantity)

    if not found:
        print("Aucun article trouvé.")

# Test de vérification du stock
with open("semantic/queries/check_stock.rq", encoding="utf-8") as file:
    query = file.read()

results = g.query(query)

print("\n--- TEST VERIFICATION DU STOCK ---")

for row in results:
    print("Article :", row.label)
    print("Stock total :", row.available)
    print("Réservé :", row.reserved)
    print("Stock libre :", row.free)
    print("---------------------------")



# Test de recherche dynamique des destinations
with open("semantic/queries/find_location.rq", encoding="utf-8") as file:
    query = file.read()

print("\n--- TEST RECHERCHE DES DESTINATIONS ---")

for term in ["salle 204", "stock"]:
    print("\nRecherche :", term)

    results = g.query(
        query,
        initBindings={"searchTerm": Literal(term)}
    )

    for row in results:
        print("Zone :", row.name)
        print("Identifiant :", row.zone)
        print("X :", row.x)
        print("Y :", row.y)
        print("Yaw :", row.yaw)