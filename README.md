# MedNav AI

A nurse types a delivery request in French on her phone, for example *« Apporte un kit de pansement à la salle 204 »*. The system understands the request, checks her rights and the stock in a semantic knowledge base, plans the route, and sends a virtual robot through a single-floor clinic. Every request ends with a clear status and stays in a shared history.

**Intended use:** a university project in semantic web and AI, built against a written specification (the *cahier des charges* v1.0, "CdC" below). It runs in simulation: the robot is virtual, the data is fictitious, and nothing is physically carried. The results show the designed behaviors work on known requests; they do **not** establish clinical reliability.

## Contents

[The problem](#the-problem) · [The solution](#the-solution) · [Architecture](#architecture) · [Design decisions](#design-decisions-and-trade-offs) · [Implementation](#implementation) · [Results](#results) · [Intended use and limitations](#intended-use-and-limitations)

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

## Architecture

```mermaid
flowchart LR
    N["Nurse\n(React, phone)"] -->|"contract A"| F["Flask API\n+ MySQL"]
    F --> W["Worker"]
    W -->|"text"| P["Parser\n(Gemini)"]
    P -->|"contract B"| W
    W -->|"role + words"| SEM["Semantic service\n(Fuseki, SPARQL)"]
    SEM -->|"contract C"| W
    W --> PL["Planner\n(deterministic)"]
    W -->|"contract E"| ST["Stock\n(Fuseki)"]
    W -->|"contract D"| R["Robot\n(ROS 2 / Nav2)"]
```

The order follows the delivery sequence of the CdC (figure 6): understand, verify, reserve one unit, go to the pickup zone, load virtually, go to the destination, deliver virtually, return to base.

| Part | Owner | Role |
|---|---|---|
| **Web app** (React) | Hassan | Login, request form, live mission page, shared history with search and filters |
| **API and worker** (Flask, MySQL) | Hassan | Sessions, validation, mission queue, statuses, event journal; calls every other part |
| **Parser** (`intelligence/`) | Soufiane | French sentence to contract B, through Gemini; one retry if the output is malformed |
| **Planner** (`intelligence/`) | Soufiane | Verified places to five ordered steps; no model involved |
| **Semantic service** (`semantic/`) | Yahya | Ontology, data, SPARQL: item, permission, stock, poses, refusal codes; owns the stock |
| **ROS Bridge, Nav2** (`robotics/`) | Mohammed | Not in this repository yet: the robot is simulated by a mock |
| **Gazebo clinic** (`simulation/`) | Nizar | Not in this repository yet: zone poses and the robot base come from it |

The worker runs two loops. Intake (parser, semantic check, planning, reservation) can take seconds, so it runs apart from execution (robot steps, stock settlement), which must never wait.

## Design decisions and trade-offs

| Decision | Why | Cost |
|---|---|---|
| **The LLM fills four fields, nothing more** | A model cannot invent an identifier, a right, or a pose if it is never asked for one | Synonyms depend on the knowledge base: a word it does not know is refused |
| **Rights and places come from SPARQL** on an OWL ontology | Explicit, inspectable rules; the CdC asks for a semantic layer | Matching is by substring: *« salle 20 »* would find *Salle 204* |
| **A deterministic planner** after the semantic check | Same input, same plan; a plan that uses an unverified place is rejected | No route optimization: always pickup, dropoff, base |
| **The semantic service is the only stock owner** | One SPARQL update per operation, so Fuseki applies it in one transaction | Flask cannot read quantities by itself; it asks |
| **Stock operations are idempotent by `mission_id`** | A lost answer is simply retried, without counting twice | A rebuilt MySQL restarts at `MIS-0001`, so Fuseki must be rebuilt with it |
| **All state in MySQL, the worker polls** | A crash or restart loses nothing; one robot, one queue | Polling every second instead of events |
| **Parts are called as Python modules**, not HTTP services | Fewer moving parts for a student project | Everything runs on one machine |
| **The fictitious robot base is accepted only by the simulated robot** | A real ROS Bridge must never receive an invented pose | The real robot cannot run until the team agrees on the base pose |

## Implementation

| Layer | Technology |
|---|---|
| Web app | React 19, React Router, Vite; Vitest and Testing Library |
| API | Flask 3.1, Flask-SQLAlchemy, Pydantic 2 (strict contracts) |
| Database | MySQL 8: users, sessions, missions, steps, append-only events |
| Parser | Gemini (`gemini-3.5-flash-lite`) through its REST API |
| Knowledge base | OWL / RDF ontology, SPARQL, Apache Jena Fuseki 5.6, rdflib 7.6 |
| Robot | Mock bridge in this repository; ROS 2 Jazzy, Nav2 and Gazebo Harmonic planned (CdC) |

Key mechanisms:

- **Sessions.** A random token in an HttpOnly cookie; MySQL keeps only its SHA-256 digest. The role is read again from MySQL on every request, so a change applies at once. A change sent from another origin is refused (403). A session lasts 8 hours.
- **Bounded time.** 20 s per Gemini call (`LLM_TIMEOUT`), 10 s per semantic call, 10 minutes per navigation step. A service that does not answer gives `FAILED` with `SERVICE_TIMEOUT` or `SERVICE_UNAVAILABLE`; the next mission still runs.
- **Safe stock.** The reservation is journaled *before* the call. Delivered missions are committed; failed or refused ones are released; a mission interrupted after loading keeps its reservation, because the load is still on the robot (CdC 3.2).
- **Traceable missions.** Every status change, step, navigation state, stock operation, and service error is an event in MySQL, with its source (`LLM`, `SEMANTIC`, `PLANNER`, `STOCK`, `ROS_BRIDGE`, `WORKER` or the nurse).
- **Live page.** The mission page reads the mission every 2 s until a final status; the dashboard lists the requests of the day.

## Results

All figures below come from single runs on one Windows laptop, with Gemini `gemini-3.5-flash-lite`, Fuseki 5.6 in memory, MySQL 8, and the **simulated** robot. They show that the parts work together on known requests; a single run cannot show run-to-run variance.

**Live run through the web stack** (2026-12-11): each request sent through Vite, Flask and the worker, exactly as the dashboard sends it, with the real parser, semantic service, and planner.

| Request | Account | Result | Time to final status |
|---|---|---|---|
| *Apporte un kit de pansement à la salle 204* | standard | `COMPLETED`, five steps done | 25.7 s |
| *Apporte le dossier de démonstration au bureau médical* | standard | `REJECTED`, `NOT_AUTHORIZED` | 4.3 s |
| *Apporte un kit de pansement à la réception principale* | standard | `COMPLETED`, five steps done | 17.8 s |
| *Apporte du paracétamol à la salle 204* | majeure | `REJECTED`, `POSE_NOT_FOUND` (the pharmacy has no pose yet) | 4.2 s |
| *Apporte un kit de pansement à la salle 999* | standard | `REJECTED`, `DESTINATION_NOT_FOUND` | 5.1 s |
| *Bonjour, comment vas-tu ?* | standard | `REJECTED`, `NEEDS_CLARIFICATION` | 4.3 s |

After the two deliveries, the dressing-kit stock in Fuseki went from 15 to 13 and its reservations came back to their starting value: each delivery was counted once.

| Measure | Result |
|---|---|
| Parser on `intelligence/examples/commandes.json` (16 French commands, 5 of them to clarify) | 16/16 correct, 0 LLM errors, 5.90 s mean latency (2026-12-11) |
| Parser, 12 commands of the backend's real-LLM test | 11/12 (2026-12-10); the 12th exceeded the 20 s limit and passed 3 times out of 3 when run again |
| 20 simultaneous reservations of the last unit, on Fuseki | exactly 1 accepted, in 3 runs out of 3 |
| Backend tests, with MySQL and Fuseki | 362 passed, 24 skipped (12 opt in to real Gemini calls, 12 need the real robot) |
| Parser and planner tests / semantic tests / contract C checks | 41 / 31 / 6 of 6 passed |
| Web app tests | 40 passed |

The time to a final status is mostly the simulated robot's steps, polled once a second, plus one Gemini call. The semantic refusals take about 4 s, nearly all of it Gemini. The web app tests are sensitive to machine load: with the API, worker, Vite, and Fuseki all running, 2 history tests hit their 5 s limit; they pass when run alone.

## Intended use and limitations

**Intended for:** demonstrating, in simulation, how a language model, a semantic knowledge base, and a strict backend can share the work of a delivery request without the model deciding anything it should not.

**Not intended for:** real patients, real medicines, real medical files, or a real robot near people.

- **No real robot yet.** The ROS Bridge, Nav2, and the Gazebo clinic (Mohammed and Nizar) are not in this repository. The robot is a mock that moves no one; its base pose is fictitious and is refused by any real bridge.
- **Missing poses.** The pharmacy has no recorded pose, so every medicine request ends in `POSE_NOT_FOUND`, even for a senior nurse. That is the designed behavior: no pose is invented.
- **Matching is literal.** SPARQL compares text by substring, without ignoring accents. An accented spelling needs a synonym (`skos:altLabel`) in the knowledge base, and *« salle 20 »* would match *Salle 204*.
- **Some identifiers are provisional.** `seringues` and `medicament` are marked provisional in the semantic service; contracts D (navigation) and E (stock) are proposals not yet signed off by the team.
- **Fuseki runs in memory.** A restart loses the reservations; the data must be reloaded, as described in [semantic/FUSEKI.md](semantic/FUSEKI.md).
- **Small evaluation.** 16 parser commands and 6 live missions, single runs. Treat them as evidence the mechanism works, not as an accuracy figure.
- **Gemini sets the pace and the quota.** Each request costs one or two model calls; free-tier quotas are small, and a slow answer ends in `SERVICE_TIMEOUT` after 20 s.
- **Scope of the CdC V1.** Loading and unloading are virtual, there are two nurse roles, and notifications stay in the web app. Login attempts are not rate-limited, and the ontology has no demonstrated OWL inference yet.
- **Security.** The Gemini key lives only in `.env`, which Git ignores, and travels in a request header, never in a URL or a log. Passwords are stored as scrypt hashes. Development accounts share one password and must never reach a real deployment.
