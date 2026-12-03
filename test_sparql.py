from rdflib import Graph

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