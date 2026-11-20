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