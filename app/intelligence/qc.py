from app.intelligence.schemas import FactCheckOutput, QCOutput, ScriptOutput


def evaluate_qc(
    provider_report: QCOutput,
    script: ScriptOutput,
    fact_check: FactCheckOutput,
    known_source_urls: set[str],
    brand_context: dict | None = None,
) -> QCOutput:
    findings = list(provider_report.findings)
    referenced = {str(url) for url in script.reference_urls}
    for beat in script.beats:
        referenced.update(str(url) for url in beat.source_urls)
    if referenced - known_source_urls:
        findings.append("Script cites a URL that is absent from the stored research sources.")

    unsupported = list(
        dict.fromkeys(provider_report.unsupported_claims + fact_check.unsupported_claims)
    )
    if unsupported:
        findings.append("One or more factual claims lack verified source support.")
    if not script.beats or script.estimated_duration_seconds <= 0:
        findings.append("Script is missing required production structure or duration.")
    elif sum(beat.estimated_seconds for beat in script.beats) != script.estimated_duration_seconds:
        findings.append("Beat durations do not match the total estimated script duration.")

    minimum_duration = (brand_context or {}).get("minimum_duration_seconds")
    if minimum_duration and script.estimated_duration_seconds < minimum_duration:
        findings.append("Estimated script duration is below the approved brand minimum.")

    target_duration = (brand_context or {}).get("target_duration_seconds")
    if target_duration and script.estimated_duration_seconds > target_duration:
        findings.append("Estimated script duration exceeds the approved brand duration target.")

    return QCOutput(
        passed=provider_report.passed and not findings,
        findings=list(dict.fromkeys(findings)),
        unsupported_claims=unsupported,
    )
