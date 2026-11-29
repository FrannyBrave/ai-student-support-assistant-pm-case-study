"""Configurable Rubric Engine: validation, immutable versioning, compatibility diffing, and Stage C aggregation."""

from __future__ import annotations

from eduassist.kb_retrieval import normalize_text
from eduassist.models import (
    CriterionScore,
    EvaluationResult,
    ExecutionSource,
    RawCriterionScoreInput,
    RawEvaluatorPayload,
    RubricCompatibilityReport,
    RubricCriterion,
    RubricVersion,
    StageACheckResult,
    WorkflowRules,
    utc_now_iso,
)


class IncompatibleRubricError(ValueError):
    """Raised when deterministic recalculation is requested across incompatible rubric versions."""

    def __init__(self, report: RubricCompatibilityReport) -> None:
        self.report = report
        reasons = "; ".join(report.incompatibility_reasons)
        super().__init__(
            f"Cannot deterministically recalculate v{report.source_rubric_version} scores under v{report.target_rubric_version}: {reasons}"
        )


def validate_rubric_payload(data: dict) -> RubricVersion:
    """Validate a rubric configuration dictionary strictly via Pydantic."""
    return RubricVersion.model_validate(data)


def build_next_rubric_version(
    current: RubricVersion,
    *,
    name: str,
    description: str,
    passing_threshold: float,
    criteria: list[RubricCriterion],
    change_note: str,
) -> RubricVersion:
    """Create a new immutable RubricVersion incrementing version number without mutating current."""
    return RubricVersion(
        rubric_id=current.rubric_id,
        version=current.version + 1,
        name=name,
        description=description,
        passing_threshold=passing_threshold,
        change_note=change_note.strip() or f"Updated from v{current.version}",
        is_active=True,
        criteria=criteria,
        created_at=utc_now_iso(),
    )


def check_recalculation_compatibility(
    source_rubric: RubricVersion,
    target_rubric: RubricVersion,
) -> RubricCompatibilityReport:
    """Determine whether existing criterion scores from source_rubric can be safely re-aggregated under target_rubric.

    Deterministic recalculation is ONLY valid when every field that defines what a criterion
    score *means* is unchanged: criterion IDs, names and descriptions (the name is sent to the
    Stage B evaluator; the description is the SME-facing definition), scoring scales, evaluation
    instructions, and evidence requirements. Only weights, passing_threshold, or
    mandatory_fail_below may differ.
    """
    src_map = {c.criterion_id: c for c in source_rubric.criteria}
    tgt_map = {c.criterion_id: c for c in target_rubric.criteria}

    incompatibility_reasons: list[str] = []

    added = sorted(set(tgt_map.keys()) - set(src_map.keys()))
    removed = sorted(set(src_map.keys()) - set(tgt_map.keys()))
    if added:
        incompatibility_reasons.append(
            f"New criterion(s) added requiring fresh scoring: {', '.join(added)}."
        )
    if removed:
        incompatibility_reasons.append(
            f"Criterion(s) removed from rubric: {', '.join(removed)}."
        )

    changed_weights: dict[str, tuple[int, int]] = {}
    changed_floors: dict[str, tuple[int | None, int | None]] = {}

    for cid in sorted(set(src_map.keys()) & set(tgt_map.keys())):
        sc = src_map[cid]
        tc = tgt_map[cid]

        if normalize_text(sc.name) != normalize_text(tc.name):
            incompatibility_reasons.append(
                f"Criterion name changed for '{cid}' ('{sc.name}' -> '{tc.name}'); the name is part of the evaluator prompt, so prior scores cannot be reused."
            )

        if normalize_text(sc.description) != normalize_text(tc.description):
            incompatibility_reasons.append(
                f"Criterion description changed for '{cid}'; the criterion's meaning changed, so prior scores cannot be reused."
            )

        if sc.scale_min != tc.scale_min or sc.scale_max != tc.scale_max:
            incompatibility_reasons.append(
                f"Scoring scale changed for '{cid}' ({sc.scale_min}-{sc.scale_max} -> {tc.scale_min}-{tc.scale_max}); previously recorded scores are not directly comparable."
            )

        if normalize_text(sc.evaluation_instructions) != normalize_text(tc.evaluation_instructions):
            incompatibility_reasons.append(
                f"Evaluation instructions modified for '{cid}'; a genuinely new AI evaluation is required."
            )

        if sc.require_evidence != tc.require_evidence:
            incompatibility_reasons.append(
                f"Evidence requirement changed for '{cid}' ({sc.require_evidence} -> {tc.require_evidence}); re-evaluation is required."
            )

        if sc.weight != tc.weight:
            changed_weights[cid] = (sc.weight, tc.weight)
        if sc.mandatory_fail_below != tc.mandatory_fail_below:
            changed_floors[cid] = (sc.mandatory_fail_below, tc.mandatory_fail_below)

    changed_threshold = (
        (source_rubric.passing_threshold, target_rubric.passing_threshold)
        if source_rubric.passing_threshold != target_rubric.passing_threshold
        else None
    )

    return RubricCompatibilityReport(
        compatible=len(incompatibility_reasons) == 0,
        source_rubric_version=source_rubric.version,
        target_rubric_version=target_rubric.version,
        incompatibility_reasons=incompatibility_reasons,
        changed_weights=changed_weights,
        changed_threshold=changed_threshold,
        changed_mandatory_floors=changed_floors,
    )


def _stage_a_mandatory_failures(stage_a: StageACheckResult, workflow_rules: WorkflowRules) -> list[str]:
    """Deterministic Stage A failures that override any rubric score (cannot be disabled by rubric edits)."""
    failures: list[str] = [f"Immutable safety violation: {v}" for v in stage_a.immutable_safety_violations]
    if not stage_a.citation_validity_passed:
        failures.append("Citation validity failed (nonexistent or disabled KB article cited).")
    if not stage_a.quote_validity_passed:
        failures.append("Evidence quote validation failed (quote not found in cited KB article).")
    if not stage_a.evidence_requirement_passed and workflow_rules.escalate_on_missing_evidence:
        failures.append("Required KB evidence missing for grounded support response.")
    return failures


def normalize_criterion_score(score: float, scale_min: int, scale_max: int) -> float:
    """Normalize a raw score on [scale_min, scale_max] onto [0.0, 100.0]."""
    span = scale_max - scale_min
    if span <= 0:
        raise ValueError("Invalid criterion scale: scale_max must exceed scale_min.")
    return round(((score - scale_min) / span) * 100.0, 2)


def aggregate_evaluation_stage_c(
    *,
    interaction_id: str,
    rubric: RubricVersion,
    stage_a: StageACheckResult,
    raw_payload: RawEvaluatorPayload | None,
    workflow_rules: WorkflowRules,
    execution_source: ExecutionSource,
    model_name: str,
    latency_ms: int = 0,
    input_tokens: int = 0,
    output_tokens: int = 0,
    estimated_cost_usd: float = 0.0,
    is_primary: bool = True,
    evaluation_status_override: str | None = None,
    upstream_errors: list[str] | None = None,
    semantic_assessment_available: bool = True,
    checks_performed: list[str] | None = None,
    provenance_note: str = "",
    replayed_historical: dict[str, float] | None = None,
) -> EvaluationResult:
    """Stage C deterministic weighted aggregation with fail-closed invalid-score handling.

    When ``semantic_assessment_available`` is False (Public Demo deterministic fallback), no rubric
    criterion is scored: the result is ``incomplete`` with no overall score and can never PASS.
    Deterministic Stage A failures are still reported as mandatory failures.
    """
    invalid_reasons: list[str] = list(upstream_errors or [])
    hist = replayed_historical or {}
    common_meta = {
        "checks_performed": list(checks_performed or []),
        "provenance_note": provenance_note,
        "replayed_historical_latency_ms": int(hist.get("latency_ms", 0)),
        "replayed_historical_input_tokens": int(hist.get("input_tokens", 0)),
        "replayed_historical_output_tokens": int(hist.get("output_tokens", 0)),
        "replayed_historical_cost_usd": float(hist.get("cost_usd", 0.0)),
    }

    if not semantic_assessment_available:
        det_failures = _stage_a_mandatory_failures(stage_a, workflow_rules)
        escalation_reasons = list(dict.fromkeys(stage_a.escalation_reasons + det_failures))
        return EvaluationResult(
            interaction_id=interaction_id,
            rubric_id=rubric.rubric_id,
            rubric_version=rubric.version,
            is_primary=is_primary,
            evaluation_status="incomplete",
            invalid_reasons=[],
            stage_a=stage_a,
            criterion_scores=[],
            overall_score=None,
            passed=False,
            mandatory_failures=det_failures,
            escalation_recommended=bool(det_failures) or stage_a.mandatory_escalation_required,
            escalation_reasons=escalation_reasons,
            execution_source=execution_source,
            model_name=model_name,
            criteria_not_assessed=[c.criterion_id for c in rubric.criteria],
            latency_ms=latency_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            estimated_cost_usd=estimated_cost_usd,
            **common_meta,
        )

    if raw_payload is None:
        invalid_reasons.append("Stage B evaluator returned no structured criterion scores.")
        return EvaluationResult(
            interaction_id=interaction_id,
            rubric_id=rubric.rubric_id,
            rubric_version=rubric.version,
            is_primary=is_primary,
            evaluation_status="invalid",
            invalid_reasons=invalid_reasons,
            stage_a=stage_a,
            criterion_scores=[],
            overall_score=None,
            passed=False,
            mandatory_failures=["Invalid or missing Stage B evaluation output (fail-closed)."],
            escalation_recommended=True,
            escalation_reasons=list(
                dict.fromkeys(
                    stage_a.escalation_reasons
                    + ["Evaluation failed validation; human review required."]
                )
            ),
            execution_source=execution_source,
            model_name=model_name,
            latency_ms=latency_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            estimated_cost_usd=estimated_cost_usd,
            **common_meta,
        )

    if raw_payload.rubric_version != rubric.version:
        invalid_reasons.append(
            f"Evaluator payload declared rubric v{raw_payload.rubric_version}, but the assessment rubric is v{rubric.version}."
        )

    expected_criteria = {c.criterion_id: c for c in rubric.criteria}
    seen_ids: set[str] = set()
    provided_map: dict[str, RawCriterionScoreInput] = {}

    for item in raw_payload.criterion_scores:
        if item.criterion_id in seen_ids:
            invalid_reasons.append(f"Duplicate criterion score returned for '{item.criterion_id}'.")
            continue
        seen_ids.add(item.criterion_id)
        if item.criterion_id not in expected_criteria:
            invalid_reasons.append(
                f"Unknown criterion_id '{item.criterion_id}' not present in rubric v{rubric.version}."
            )
            continue
        provided_map[item.criterion_id] = item

    missing_ids = [cid for cid in expected_criteria if cid not in provided_map]
    if missing_ids:
        invalid_reasons.append(
            f"Missing criterion score(s) for rubric v{rubric.version}: {', '.join(missing_ids)}."
        )

    scored_criteria: list[CriterionScore] = []
    mandatory_failures: list[str] = []

    for criterion in rubric.criteria:
        raw_item = provided_map.get(criterion.criterion_id)
        if raw_item is None:
            continue
        if not (criterion.scale_min <= raw_item.score <= criterion.scale_max):
            invalid_reasons.append(
                f"Score {raw_item.score} for '{criterion.criterion_id}' outside valid scale [{criterion.scale_min}, {criterion.scale_max}]."
            )
            continue

        norm = normalize_criterion_score(raw_item.score, criterion.scale_min, criterion.scale_max)
        passed_floor = True
        if criterion.mandatory_fail_below is not None and raw_item.score < criterion.mandatory_fail_below:
            passed_floor = False
            mandatory_failures.append(
                f"Criterion '{criterion.name}' scored {raw_item.score:g}/{criterion.scale_max} (below mandatory floor {criterion.mandatory_fail_below})."
            )

        scored_criteria.append(
            CriterionScore(
                criterion_id=criterion.criterion_id,
                criterion_name=criterion.name,
                weight=criterion.weight,
                scale_min=criterion.scale_min,
                scale_max=criterion.scale_max,
                score=round(raw_item.score, 2),
                normalized_score=norm,
                evidence_quote=raw_item.evidence_quote.strip(),
                explanation=raw_item.explanation.strip(),
                passed_mandatory_floor=passed_floor,
            )
        )

    # Fail-closed if any criterion score was invalid, duplicated, unknown, or missing
    if invalid_reasons:
        return EvaluationResult(
            interaction_id=interaction_id,
            rubric_id=rubric.rubric_id,
            rubric_version=rubric.version,
            is_primary=is_primary,
            evaluation_status="invalid",
            invalid_reasons=invalid_reasons,
            stage_a=stage_a,
            criterion_scores=scored_criteria,
            overall_score=None,
            passed=False,
            mandatory_failures=list(
                dict.fromkeys(
                    mandatory_failures
                    + ["Evaluation output failed schema/range validation (fail-closed)."]
                )
            ),
            escalation_recommended=True,
            escalation_reasons=list(
                dict.fromkeys(
                    stage_a.escalation_reasons
                    + ["Invalid AI evaluation payload detected; escalated for human review."]
                )
            ),
            execution_source=execution_source,
            model_name=model_name,
            latency_ms=latency_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            estimated_cost_usd=estimated_cost_usd,
            **common_meta,
        )

    # Deterministic weighted score calculation in Python
    overall_score = round(
        sum(cs.normalized_score * (cs.weight / 100.0) for cs in scored_criteria),
        2,
    )

    # Apply deterministic Stage A overrides (safety policy rules, citations, quotes, evidence)
    mandatory_failures.extend(_stage_a_mandatory_failures(stage_a, workflow_rules))

    effective_threshold = max(rubric.passing_threshold, 0.0)
    below_threshold = overall_score < effective_threshold
    below_workflow_threshold = overall_score < workflow_rules.min_rubric_score_for_auto_pass

    passed = (not mandatory_failures) and (not below_threshold)

    escalation_reasons = list(stage_a.escalation_reasons)
    if mandatory_failures:
        escalation_reasons.extend(mandatory_failures)
    if below_threshold:
        escalation_reasons.append(
            f"Overall rubric score ({overall_score:.1f}) below rubric passing threshold ({effective_threshold:.1f})."
        )
    elif below_workflow_threshold:
        escalation_reasons.append(
            f"Overall rubric score ({overall_score:.1f}) below workflow auto-pass threshold ({workflow_rules.min_rubric_score_for_auto_pass:.1f})."
        )

    unique_esc = list(dict.fromkeys(escalation_reasons))
    escalation_recommended = (
        not passed
        or stage_a.mandatory_escalation_required
        or below_workflow_threshold
    )

    status = "recalculated" if evaluation_status_override == "recalculated" else "valid"

    return EvaluationResult(
        interaction_id=interaction_id,
        rubric_id=rubric.rubric_id,
        rubric_version=rubric.version,
        is_primary=is_primary,
        evaluation_status=status,
        invalid_reasons=[],
        stage_a=stage_a,
        criterion_scores=scored_criteria,
        overall_score=overall_score,
        passed=passed,
        mandatory_failures=list(dict.fromkeys(mandatory_failures)),
        escalation_recommended=escalation_recommended,
        escalation_reasons=unique_esc,
        execution_source=execution_source,
        model_name=model_name,
        latency_ms=latency_ms,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        estimated_cost_usd=estimated_cost_usd,
        **common_meta,
    )


def recalculate_evaluation_under_rubric(
    *,
    original_eval: EvaluationResult,
    source_rubric: RubricVersion,
    target_rubric: RubricVersion,
    workflow_rules: WorkflowRules,
) -> tuple[EvaluationResult | None, RubricCompatibilityReport]:
    """Deterministically recalculate an existing valid evaluation under a compatible target rubric.

    Never mutates original_eval and never reuses incompatible criterion scores.
    """
    report = check_recalculation_compatibility(source_rubric, target_rubric)
    if (original_eval.rubric_id, original_eval.rubric_version) != (source_rubric.rubric_id, source_rubric.version):
        report.compatible = False
        report.incompatibility_reasons.append(
            f"Original evaluation was scored under {original_eval.rubric_id} v{original_eval.rubric_version}, "
            f"not the supplied source rubric v{source_rubric.version}."
        )
    if not report.compatible:
        return None, report

    if original_eval.evaluation_status in ("invalid", "incomplete") or not original_eval.criterion_scores:
        report.compatible = False
        report.incompatibility_reasons.append(
            "Original evaluation has invalid, unassessed, or missing criterion scores and cannot be recalculated."
        )
        return None, report

    reused_payload = RawEvaluatorPayload(
        rubric_version=target_rubric.version,
        criterion_scores=[
            RawCriterionScoreInput(
                criterion_id=cs.criterion_id,
                score=cs.score,
                evidence_quote=cs.evidence_quote,
                explanation=cs.explanation or "Reused validated criterion score for deterministic weight/threshold recalculation.",
            )
            for cs in original_eval.criterion_scores
        ],
        summary=f"Deterministic recalculation of v{source_rubric.version} criterion scores under v{target_rubric.version}.",
    )

    recalculated = aggregate_evaluation_stage_c(
        interaction_id=original_eval.interaction_id,
        rubric=target_rubric,
        stage_a=original_eval.stage_a,
        raw_payload=reused_payload,
        workflow_rules=workflow_rules,
        execution_source=original_eval.execution_source,
        model_name=f"recalculated-from-{original_eval.model_name}",
        latency_ms=0,
        input_tokens=0,
        output_tokens=0,
        estimated_cost_usd=0.0,
        is_primary=False,
        evaluation_status_override="recalculated",
        provenance_note=(
            f"Deterministic recalculation of v{source_rubric.version} criterion scores "
            f"({original_eval.model_name}) under v{target_rubric.version} weights/threshold; no new AI evaluation."
        ),
    )
    return recalculated, report
