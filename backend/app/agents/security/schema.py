from typing import Literal

from pydantic import BaseModel, Field

from app.agents.findings import Finding, Severity

# https://top10.owasp.org/2025/0x00_2025-Introduction/
OWASP = {
    "A01": "Broken Access Control",
    "A02": "Security Misconfiguration",
    "A03": "Software Supply Chain Failures",
    "A04": "Cryptographic Failures",
    "A05": "Injection",
    "A06": "Insecure Design",
    "A07": "Authentication Failures",
    "A08": "Software or Data Integrity Failures",
    "A09": "Security Logging and Alerting Failures",
    "A10": "Mishandling of Exceptional Conditions",
}
Part = Literal["secrets", "packages", "code", "probe"]
State = Literal["problem", "ok", "not_checked"]


class Check(BaseModel):
    """One thing that was looked at, or could not be."""

    title: str
    category: str  # OWASP
    state: State
    detail: str = ""


class Category(BaseModel):
    code: str
    name: str
    state: State
    findings: int
    checks: list[Check]


class SecurityReport(BaseModel):
    summary: str
    parts: list[Part]  # what this scan looked at
    partial: bool  # it saw only the changed lines, not all of the code
    counts: dict[str, int]  # findings by severity
    findings: list[Finding]
    owasp: list[Category]
    files: int
    packages: int
    requests: int
    notes: list[str] = []


# --- What the model answers -------------------------------------------------------------------------------


class CodeProblem(BaseModel):
    title: str = Field(description="The weakness in at most twelve words, without the name of the file.")
    detail: str = Field(description="How it can be abused, in one to three sentences.")
    severity: Severity
    owasp: Literal["A01", "A02", "A03", "A04", "A05", "A06", "A07", "A08", "A09", "A10"]
    cwe: str = Field(description="Such as CWE-89.")
    file: str = Field(description="The path, exactly as given.")
    quote: str = Field(description="The line of code that shows it, copied exactly.")
    recommendation: str = Field(description="What to change, in one or two sentences.")


class CodeReview(BaseModel):
    problems: list[CodeProblem]
