import pytest

from planner import build_plan
from schemas import Location, SemanticResponse

# Pose of the robot base: FICTITIOUS, for tests only. The real one must come
# from Nizar and Mohammed (Guide 04, 08); it is not known yet.
TEST_HOME = Location(zone_id="base_test", frame="map", x=0.0, y=0.0, yaw=0.0)


@pytest.fixture
def answer(examples):
    data = examples("reponses_semantiques.json")
    return lambda name: SemanticResponse(**data[name])


def plan_of(answer, name, home=TEST_HOME):
    return build_plan(answer(name), home, "MIS-0001").model_dump(mode="json")


def test_nominal_plan_is_pickup_dropoff_home(answer):
    verified = answer("materiel_autorise")
    plan = plan_of(answer, "materiel_autorise")
    assert plan["status"] == "PLANNED" and plan["reason_code"] is None
    assert [(s["step_id"], s["type"], s["zone_id"]) for s in plan["steps"]] == [
        ("STEP-01", "NAVIGATE_PICKUP", "stock"), ("STEP-02", "LOAD", "stock"),
        ("STEP-03", "NAVIGATE_DROPOFF", "salle_204"), ("STEP-04", "UNLOAD", "salle_204"),
        ("STEP-05", "NAVIGATE_HOME", "base_test")]
    # poses copied unchanged; only navigation steps have one
    targets = [s["target"] for s in plan["steps"]]
    assert targets[0] == verified.pickup.model_dump(exclude={"zone_id"})
    assert targets[2] == verified.dropoff.model_dump(exclude={"zone_id"})
    assert targets[4] == TEST_HOME.model_dump(exclude={"zone_id"})
    assert targets[1] is None and targets[3] is None


def test_plan_is_reproducible(answer):
    assert plan_of(answer, "materiel_autorise") == plan_of(answer, "materiel_autorise")


def test_dossier_goes_to_its_fixed_destination(answer):
    steps = plan_of(answer, "dossier_majeure")["steps"]
    assert [s["zone_id"] for s in steps[:4:2]] == ["reception_principale", "bureau_medical_restreint"]


@pytest.mark.parametrize("name,code", [
    ("medicament_standard", "NOT_AUTHORIZED"),          # T-02
    ("stock_insuffisant", "OUT_OF_STOCK"),              # T-04
    ("destination_inconnue", "DESTINATION_NOT_FOUND"),  # allowed and available, not resolved
    ("medicament_majeure_sans_pose", "POSE_NOT_FOUND"), # pharmacy without pose
    ("article_introuvable", "ITEM_NOT_FOUND"),
])
def test_refusal_keeps_the_code_received_and_has_no_step(answer, name, code):
    plan = plan_of(answer, name)
    assert (plan["status"], plan["reason_code"], plan["steps"]) == ("REJECTED", code, [])


def test_no_robot_base_means_no_plan(answer):
    plan = plan_of(answer, "materiel_autorise", home=None)
    assert (plan["status"], plan["reason_code"], plan["steps"]) == ("REJECTED", "POSE_NOT_FOUND", [])


@pytest.mark.parametrize("change,code", [
    ({"allowed": False, "reason_code": None}, "NOT_AUTHORIZED"),
    ({"available": False, "reason_code": None}, "OUT_OF_STOCK"),
    ({"dropoff": None}, "POSE_NOT_FOUND"),
])
def test_fallback_codes_come_from_the_shared_schema(answer, change, code):
    verified = answer("materiel_autorise").model_copy(update=change)
    plan = build_plan(verified, TEST_HOME, "MIS-0001")
    assert (plan.status, plan.reason_code, plan.steps) == ("REJECTED", code, [])
