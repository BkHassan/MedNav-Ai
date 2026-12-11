# MedNav AI

A nurse types a delivery request in French on her phone, for example *« Apporte un kit de pansement à la salle 204 »*. The system understands the request, checks her rights and the stock in a semantic knowledge base, plans the route, and sends a virtual robot through a single-floor clinic. Every request ends with a clear status and stays in a shared history.

**Intended use:** a university project in semantic web and AI, built against a written specification (the *cahier des charges* v1.0, "CdC" below). It runs in simulation: the robot is virtual, the data is fictitious, and nothing is physically carried. The results show the designed behaviors work on known requests; they do **not** establish clinical reliability.

## Contents

[The problem](#the-problem) · [The solution](#the-solution)

## The problem

In a clinic, nurses regularly need an item brought to a room: a dressing kit, gloves, a medicine from the pharmacy, a file from the reception. Today someone walks to fetch it. A delivery robot could do the walking, but the hard part is not the driving. It is everything that must be right **before** the robot moves:

- **The request is free text.** Nurses write the way they speak: *« Il faudrait déposer du matériel de pansement à la réception »*. A form with drop-down lists is slower than walking.
- **Not every nurse may order everything.** In the CdC example, a standard nurse orders ordinary supplies; a senior nurse (*infirmière majeure*) may also order a medicine or a restricted file.
- **The robot must never go somewhere invented.** A language model asked "where is the pharmacy?" will answer with plausible coordinates. A robot that drives to invented coordinates is worse than no robot.
- **Stock is shared.** Two nurses asking for the last unit at the same moment must not both be told yes, and one delivery must never be counted twice.
- **There is one robot.** Requests must queue, and a robot that failed halfway must be checked by a person before the next mission starts.

So the requirement is not "let an AI drive a robot". It is:

1. Use the language model only to read the request, never to decide rights, stock, or positions.
2. Decide rights, stock, and positions from an explicit knowledge base, and refuse with a reason when it has no answer.
3. Record every step, so each request can be traced from the sentence typed to the robot's return.

## The solution

Every request ends in one of these outcomes, and the nurse sees which one and why:

| Outcome | When | What the nurse sees |
|---|---|---|
| `COMPLETED` | Allowed, in stock, places known; the robot delivered and came back to its base | The steps, each one done |
| `REJECTED` | Ambiguous request, refused permission, unknown item or place, no stock | The reason in French, and the robot did not move |
| `FAILED` / `INTERRUPTED` | A service did not answer, or navigation failed before / after loading | What happened, and whether the item was delivered |

Four principles shape the design:

- **The model reads, the code decides.** The LLM turns the sentence into four fields (contract B): intent, item words, destination words, and whether clarification is needed. It never produces an identifier, a permission, a quantity, or a coordinate.
- **Knowledge, not guesses.** Items, categories, roles, zones, and poses live in an OWL ontology queried with SPARQL on Apache Jena Fuseki. A place without a recorded pose is refused (`POSE_NOT_FOUND`); nothing fills the gap.
- **Strict contracts between the parts.** Each hand-off (A: web ↔ API, B: parser, C: semantic answer, D: navigation, E: stock) is a typed model that rejects unknown fields and wrong types. A plan that does not match the verified places is refused.
- **State in the database, not in memory.** Mission statuses, steps, and an append-only event journal live in MySQL. The worker can be stopped at any moment and resumes where it was.
