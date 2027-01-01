"""Causes and bug reports from fixed rules, for when no model is configured. They only state what the record shows."""

from app.agents.failures import evidence
from app.agents.failures.evidence import Failure
from app.agents.failures.schema import Draft, Evidence, Finding, Verdict
from app.testing.script import ApiScript


def investigate(failures: list[Failure]) -> Finding:
    f = failures[0]
    message = Evidence(source="message", quote=f.message)
    if f.outcome == "passed":
        earlier = f.detail.get("earlier", [""])[0]
        return Finding(
            verdict=Verdict.unstable,
            title=f"Passes only sometimes: {f.title}",
            root_cause="It failed at first and passed when it was tried again. Often something loads slowly, or tests use the same data.",
            confidence=50,
            evidence=[Evidence(source="message", quote=earlier)] if earlier else [],
            suggested_fix="Check what the failed attempt was waiting for. Give each test its own data.",
        )
    if f.outcome == "blocked":
        missing = f.message.startswith("Set ")
        return Finding(
            verdict=Verdict.environment,
            title="A setting is missing" if missing else "The test could not be carried out",
            root_cause=f.message,
            confidence=95 if missing else 70,
            evidence=[message],
            suggested_fix=f.message
            if missing
            else "Check that the address is right and that the application is running there.",
        )
    if isinstance(f.script, ApiScript):
        return _api(f, message)
    if f.server_errors:
        call = f.server_errors[0]
        return Finding(
            verdict=Verdict.defect,
            title=f"The server fails on {call['method']} {evidence.place(call['url'])}",
            root_cause=f"The server answered {call['status']} while the page was used, which means an error it didn't handle.",
            confidence=75,
            evidence=[
                message,
                Evidence(source="network", quote=f"{call['status']} {call['method']} {call['url']}"),
            ],
            suggested_fix="Look for this request in the server's log, and handle the error behind it.",
        )
    errors = [m["text"] for m in f.detail.get("console", []) if m["text"].startswith("Uncaught")]
    if errors:
        return Finding(
            verdict=Verdict.defect,
            title=f"A script error stops the page: {f.title}",
            root_cause=f"The page's own code failed: {errors[0]}",
            confidence=60,
            evidence=[message, Evidence(source="console", quote=errors[0])],
            suggested_fix="Fix the script error, then run the test again.",
        )
    if f.failed_step.startswith(("see ", "not see ", "address ")):
        return Finding(
            verdict=Verdict.defect,
            title=f"{f.title}: {f.message}"[:300],
            root_cause="The page works, but doesn't show what the test expects. The application or the test can be wrong.",
            confidence=40,
            evidence=[message],
            suggested_fix="Compare the screenshot with the requirement, then correct the page or the test.",
        )
    return Finding(
        verdict=Verdict.test,
        title=f"A step can't be carried out: {f.title}",
        root_cause="The test uses something that isn't on the page. Its name may have changed, or an earlier step led elsewhere.",
        confidence=40,
        evidence=[message, Evidence(source="steps", quote=f.failed_step)],
        suggested_fix="Compare the name in the step with the screenshot.",
    )


def _api(f: Failure, message: Evidence) -> Finding:
    status, wanted = f.status or 0, set(f.script.expect.status)  # type: ignore[union-attr]
    verdict, confidence = Verdict.defect, 70
    if status >= 500:
        cause, fix = (
            "The server ran into an error it didn't handle.",
            "Look for this request in the server's log.",
        )
        confidence = 80
    elif status < 400 and wanted and wanted <= {401, 403}:
        cause = "This operation doesn't check who is asking, or ignores wrong credentials."
        fix, confidence = "Require a valid sign-in for this operation, as for the others.", 85
    elif status < 400 and wanted and min(wanted) >= 400:
        cause = "The server accepts a request that it should refuse, so a check on the input is missing."
        fix, confidence = "Check this on the server, and answer with one of the expected statuses.", 80
    elif status in {401, 403} and wanted and max(wanted) < 400:
        verdict, confidence = Verdict.environment, 65
        cause = "The credentials were refused. The variable for the token may be wrong or expired."
        fix = "Set the variable again under “Where tests run”."
    elif status == 404 and wanted and 404 not in wanted:
        verdict, confidence = Verdict.environment, 50
        cause = (
            "The address or the item doesn't exist there. The API's address or the test data may be wrong."
        )
        fix = "Check the API's address, and that the item in the path exists."
    elif status == 429:
        verdict, confidence = Verdict.environment, 80
        cause, fix = "The API limits how often it can be called.", "Run fewer tests at the same time."
    elif "longer than" in f.message:
        cause, fix = (
            "The answer is slower than the test allows.",
            "Measure where the time goes for this request.",
        )
        confidence = 50
    elif f.message.startswith("In ") or "not JSON" in f.message:
        cause = "The answer doesn't have the shape that the API description promises."
        fix, confidence = "Correct the answer, or the description if the answer is right.", 75
    else:
        cause, fix, confidence = "The answer differs from what the test expects.", "Compare both.", 40
    return Finding(
        verdict=verdict,
        title=f"{f.title}: {f.message}"[:300],
        root_cause=cause,
        confidence=confidence,
        evidence=[message],
        suggested_fix=fix,
    )


def report(number: int, failures: list[Failure], finding: Finding) -> Draft:
    f = failures[0]
    if isinstance(f.script, ApiScript):
        steps = [
            f"Send {f.script.method} {f.detail.get('request', {}).get('url', f.script.path)}, with the headers and body under Logs",
            "Look at the answer",
        ]
    else:
        steps = []
        for s in f.detail.get("steps", []):
            steps.append(s["line"])
            if s["status"] != "passed":
                break
    security = f.category == "security"
    severity = "high" if security or (f.status or 0) >= 500 or f.server_errors else "medium"
    if f.category in {"performance", "localization", "visual"}:
        severity = "low"
    return Draft(
        failures=[number],
        title=finding.title[:300],
        severity=severity,
        priority="high" if severity == "high" else f.priority,  # type: ignore[arg-type]
        steps=steps,
        expected=f.expected or f.title,
        actual=" ".join(dict.fromkeys(x.message for x in failures)),
    )
