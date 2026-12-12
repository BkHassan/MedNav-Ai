from schemas import (SemanticResponse, Location, PlanResult, Step, StepType)


def _reject(mission_id: str, code: str) -> PlanResult:
    return PlanResult(mission_id=mission_id, status="REJECTED", reason_code=code)


def build_plan(resp: SemanticResponse, home: Location | None,
               mission_id: str) -> PlanResult:
    # The code received is kept (Guide 06); the fallbacks are codes of
    # contracts/semantic_response.schema.json, never invented ones.
    if not resp.allowed:
        return _reject(mission_id, resp.reason_code or "NOT_AUTHORIZED")
    if not resp.available or resp.quantity < 1:
        return _reject(mission_id, resp.reason_code or "OUT_OF_STOCK")
    # Allowed and available but unresolved (DESTINATION_NOT_FOUND, POSE_NOT_FOUND...),
    # or a missing pose, robot base included: no replacement coordinates (Guide 05).
    if resp.reason_code or resp.pickup is None or resp.dropoff is None or home is None:
        return _reject(mission_id, resp.reason_code or "POSE_NOT_FOUND")

    p, d, h = resp.pickup, resp.dropoff, home
    raw = [
        (StepType.NAVIGATE_PICKUP,  p),
        (StepType.LOAD,             p),
        (StepType.NAVIGATE_DROPOFF, d),
        (StepType.UNLOAD,           d),
        (StepType.NAVIGATE_HOME,    h),
    ]
    steps = []
    for i, (stype, loc) in enumerate(raw, start=1):
        is_nav = stype.name.startswith("NAVIGATE")
        steps.append(Step(
            step_id=f"STEP-{i:02d}", order=i, type=stype, zone_id=loc.zone_id,
            target=loc.model_dump(exclude={"zone_id"}) if is_nav else None,
        ))
    return PlanResult(mission_id=mission_id, status="PLANNED", steps=steps)