"""Patterns in code that are often a security problem. A pattern can't follow where a value comes from, so each
finding says what to check."""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from app.agents.findings import Finding, Severity
from app.agents.security.secrets import mask
from app.agents.security.source import SourceFile, is_test

PY, JS, JAVA, PHP, CS, RB, GO = (
    {".py"}, {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte"}, {".java", ".kt", ".scala", ".groovy"},
    {".php"}, {".cs", ".cshtml", ".razor"}, {".rb", ".erb"}, {".go"},
)  # fmt: skip
CODE = PY | JS | JAVA | PHP | CS | RB | GO


@dataclass
class Rule:
    title: str
    category: str
    weakness: str
    severity: Severity
    kinds: set[str]
    pattern: str
    detail: str
    advice: str
    unless: str = ""  # on the same line


_SQL = r"(?i:select\s.+?\sfrom|insert\s+into|update\s+\S+\s+set|delete\s+from)\b"
RULES = [
    Rule("SQL built from text", "A05", "CWE-89", "high", PY,
         rf"""(?:f|F)(\"\"\"|"|')[^\n]*{_SQL}[^\n]*\{{|["'][^"'\n]*{_SQL}[^"\n]*["']\s*(?:%\s*[\(\w]|\+\s*\w|\.format\()""",
         "A value is put into the text of the query. If a user can choose it, they can change the query.",
         "Pass values as parameters, such as execute(\"… where id = %s\", (id,))."),
    Rule("SQL built from text", "A05", "CWE-89", "high", JS,
         rf"`[^`\n]*{_SQL}[^`\n]*\$\{{|[\"'][^\"'\n]*{_SQL}[^\"'\n]*[\"']\s*\+\s*\w",
         "A value is put into the text of the query. If a user can choose it, they can change the query.",
         "Use placeholders of the database library, or its query builder.", unless=r"\bsql`|Prisma\.sql"),
    Rule("SQL built from text", "A05", "CWE-89", "high", JAVA | CS | GO | PHP | RB,
         rf"\"[^\"\n]*{_SQL}[^\"\n]*(?:\"\s*[+.]\s*[\w$]|\$\w|\{{\$|#\{{)|\$\"[^\"\n]*{_SQL}[^\"\n]*\{{\w|Sprintf\(\s*[\"`][^\"`\n]*{_SQL}",
         "A value is put into the text of the query. If a user can choose it, they can change the query.",
         "Use a prepared statement with parameters."),
    Rule("Code run from text", "A05", "CWE-95", "high", PY | JS | PHP | RB,
         r"(?<![\w.])(?:eval|exec)\s*\(\s*(?![\"')])|new\s+Function\s*\(\s*(?!\))",
         "Text is run as code. If a user can choose any of it, they control the server or the page.",
         "Replace it with a parser for the one format you need, such as JSON.",
         unless=r"\.exec\(|exec\(compile|\bdef |function\s+(eval|exec)|regex|RegExp"),
    Rule("Shell command built from values", "A05", "CWE-78", "high", PY,
         r"os\.(?:system|popen)\s*\(\s*(?:f[\"']|[\w.]+\s*[,)+%]|[\"'][^\"']*[\"']\s*[+%])|shell\s*=\s*True",
         "The shell reads special characters in the value as commands.",
         "Give subprocess.run a list of arguments, without shell=True."),
    Rule("Shell command built from values", "A05", "CWE-78", "high", JS,
         r"\b(?:exec|execSync)\s*\(\s*(?:`[^`]*\$\{|[\"'][^\"']*[\"']\s*\+)",
         "The shell reads special characters in the value as commands.",
         "Use execFile or spawn with a list of arguments."),
    Rule("Shell command built from values", "A05", "CWE-78", "high", PHP | JAVA | GO | RB,
         r"\b(?:shell_exec|passthru|system|popen|proc_open)\s*\([^)\n]*\$|Runtime\.getRuntime\(\)\.exec\([^)\n]*\+|exec\.Command\(\s*\"(?:sh|bash|cmd)\"[^)\n]*\+",
         "The shell reads special characters in the value as commands.",
         "Run the program directly with a list of arguments, and check the value against what you allow."),
    Rule("Page content set without escaping", "A05", "CWE-79", "medium", JS | {".html"},
         r"\.(?:innerHTML|outerHTML)\s*\+?=\s*(?![\"'][^\"'+]*[\"']\s*;?\s*$|``|\"\"|'')|dangerouslySetInnerHTML|document\.write\s*\(|\bv-html\s*=|\{@html",
         "If the content comes from a user, they can run a script in the browser of others.",
         "Set textContent, or clean the HTML with a library such as DOMPurify.", unless=r"DOMPurify|sanitize"),
    Rule("Output without escaping", "A05", "CWE-79", "medium", PHP | PY | RB | CS,
         r"echo\s+\$_(?:GET|POST|REQUEST)|\|\s*safe\b|\bmark_safe\s*\(\s*(?![\"'])|\.html_safe\b|Html\.Raw\(",
         "If the value comes from a user, they can run a script in the browser of others.",
         "Let the template escape it.", unless=r"htmlspecialchars|htmlentities"),
    Rule("Objects read from untrusted data", "A08", "CWE-502", "high", PY,
         r"\bpickle\.loads?\s*\(|\bmarshal\.loads?\s*\(|\byaml\.load\s*\((?![^)\n]*Safe)|\bdill\.loads?\s*\(|\bjsonpickle\.decode\s*\(",
         "Whoever can change the data can run code when it is read.",
         "Use JSON, or yaml.safe_load. Read a pickle only when nobody else can write it."),
    Rule("Objects read from untrusted data", "A08", "CWE-502", "high", JAVA | PHP | CS | RB,
         r"new\s+ObjectInputStream\s*\(|\bunserialize\s*\(\s*\$|new\s+BinaryFormatter\s*\(|TypeNameHandling\s*=\s*TypeNameHandling\.(?!None)|\bMarshal\.load\b|\bYAML\.load\b",
         "Whoever can change the data can run code when it is read.", "Use JSON with a fixed type."),
    Rule("Certificates are not checked", "A04", "CWE-295", "high", CODE,
         r"verify\s*=\s*False|rejectUnauthorized\s*:\s*false|NODE_TLS_REJECT_UNAUTHORIZED|InsecureSkipVerify\s*:\s*true|CERT_NONE|_create_unverified_context|CURLOPT_SSL_VERIFYPEER\s*,\s*(?:false|0)|ServerCertificateCustomValidationCallback\s*=.*true|ALLOW_ALL_HOSTNAME_VERIFIER|VERIFY_NONE",
         "Someone on the network can pretend to be the other server and read everything.",
         "Remove it. For your own certificate authority, add its certificate instead."),
    Rule("Weak hash", "A04", "CWE-328", "medium", CODE,
         r"hashlib\.(?:md5|sha1)\s*\(|createHash\(\s*[\"'](?:md5|sha1)[\"']|getInstance\(\s*\"(?:MD5|SHA-?1)\"|\b(?:md5|sha1)\s*\(\s*\$|(?:MD5|SHA1)\.(?:Create|HashData)\(|\b(?:md5|sha1)\.(?:New|Sum)\(|Digest::(?:MD5|SHA1)",
         "MD5 and SHA-1 can be forged, and are far too fast for passwords.",
         "Use SHA-256 for checks, and Argon2 or bcrypt for passwords. It is fine if this only finds equal files.",
         unless=r"usedforsecurity\s*=\s*False"),
    Rule("Weak encryption", "A04", "CWE-327", "high", CODE,
         r"(?i)\b(?:DES|RC4|Blowfish|ARC4)\.new\(|MODE_ECB|getInstance\(\s*\"(?:DES|RC4|AES/ECB)|createCipher\(|aes-\d+-ecb|des-ede",
         "This way of encrypting can be broken or shows patterns of the content.", "Use AES in GCM mode."),
    Rule("Predictable random number for a secret", "A04", "CWE-338", "medium", CODE,
         r"(?i)(?:token|secret|password|otp|nonce|session|reset|salt|api_?key)\w*\s*[:=][^=\n]*(?:Math\.random|random\.(?:random|randint|choice|choices|randrange)|\bmt_rand|\brand\(|new Random\()",
         "These numbers can be guessed.", "Use secrets in Python, crypto.randomBytes in Node.js, or SecureRandom in Java."),
    Rule("Signature of a token is not checked", "A07", "CWE-347", "critical", CODE,
         r"verify_signature[\"']?\s*:\s*False|algorithms?\s*[=:]\s*\[?\s*[\"']none[\"']|jwt\.decode\([^)\n]*verify\s*=\s*False|parseClaimsJwt\(",
         "Anyone can write a token that this code accepts.", "Check the signature, and name the one algorithm you use."),
    Rule("Debug mode is on", "A02", "CWE-489", "medium", PY | PHP | {".env", ".yml", ".yaml", ".properties"},
         r"(?m)^\s*(?:DEBUG|FLASK_DEBUG|APP_DEBUG)\s*[=:]\s*(?:True|true|1)\b|\.run\([^)\n]*debug\s*=\s*True|display_errors[\"']?\s*[,=]\s*(?:1|[\"']?On)",
         "In production, errors would show code and settings, and Flask's debugger runs code from the browser.",
         "Turn it on with an environment variable, only on developers' machines."),
    Rule("Any website may read the answers", "A02", "CWE-942", "medium", CODE,
         r"(?i)Access-Control-Allow-Origin[\"']?\s*[,:=]\s*[\"']\*|allow_origins\s*=\s*\[\s*[\"']\*|CORS_(?:ORIGIN_)?ALLOW_ALL(?:_ORIGINS)?\s*=\s*True|AllowAnyOrigin\(\)|@CrossOrigin\s*(?:\(\s*(?:origins\s*=\s*)?\"\*\"\s*\))?\s*$|origin\s*:\s*[\"']\*[\"']",
         "Every website that a signed-in person opens can call this API from their browser.",
         "List the websites that need it."),
    Rule("Protection against forged requests is off", "A01", "CWE-352", "medium", PY | JAVA | RB | CS,
         r"@csrf_exempt|csrf\(\)\s*\.disable\(\)|csrf\s*\(\s*\w+\s*->\s*\w+\.disable|AbstractHttpConfigurer::disable|skip_before_action\s+:verify_authenticity_token|\[IgnoreAntiforgeryToken",
         "Another website can send requests in the name of someone who is signed in with a cookie.",
         "Leave it on where people sign in with cookies. For an API that only takes tokens in a header, it is fine."),
    Rule("File path built from a request", "A01", "CWE-22", "high", PY | JS | PHP | JAVA,
         r"(?:open|send_file|readFile(?:Sync)?|sendFile|createReadStream|include|require|file_get_contents|new\s+File)\s*\(?[^\n;]*(?:request\.(?:args|form|GET|POST|values|query_params|getParameter)|req\.(?:query|params|body)|\$_(?:GET|POST|REQUEST))",
         "With ../ in the value, a user can reach other files.",
         "Take only the name of the file, and check that the full path stays in your folder.",
         unless=r"basename|secure_filename"),
    Rule("Request to an address from a user", "A01", "CWE-918", "high", PY | JS | PHP | JAVA,
         r"(?:requests|httpx|axios|urllib\.request)\.?(?:get|post|put|request|urlopen)?\s*\([^\n)]*(?:request\.(?:args|form|GET|POST|query_params|json)|req\.(?:query|params|body)|\$_(?:GET|POST|REQUEST))|\bfetch\s*\([^\n)]*req\.(?:query|params|body)",
         "The server can be made to call services inside your network.", "Allow only addresses from a list."),
    Rule("Redirect to an address from a user", "A01", "CWE-601", "medium", PY | JS | PHP | JAVA,
         r"redirect\s*\([^\n)]*(?:request\.(?:args|GET|POST|query_params)|req\.(?:query|params|body))|Location:\s*[\"']\s*\.\s*\$_(?:GET|REQUEST)",
         "A link to your site can lead to someone else's.", "Allow only paths on your own site."),
    Rule("Error is ignored", "A10", "CWE-390", "low", CODE,
         r"(?m)^\s*except(?:\s+(?:Base)?Exception)?(?:\s+as\s+\w+)?\s*:\s*(?:pass\b|\n\s*pass\b)|catch\s*(?:\([^)]*\))?\s*\{\s*\}",
         "When this fails, nobody finds out, and what follows may work with half a result.",
         "Handle it, or write it to the log and pass it on."),
    Rule("Details of an error are sent to the user", "A10", "CWE-209", "medium", PY | JS | JAVA | PHP | CS,
         r"(?:return|send|json|write|print|echo)\b[^\n]*(?:traceback\.format_exc|err(?:or)?\.stack\b|getStackTrace\(|printStackTrace\(\s*response|ex\.StackTrace)",
         "It shows how the application is built.", "Write it to the log, and send a general message with a number."),
    Rule("Password or token is written to the log", "A09", "CWE-532", "medium", CODE,
         r"(?i)(?:log(?:ger|ging)?\.\w+|console\.\w+|print|println)\s*\([^\n]*(?:\{|,\s*|\+\s*)\s*(?:\w+\.)*(?:password|passwd|secret|access_?token|api_?key)\b\s*(?:\}|\)|,|\+)",
         "Logs are read by more people than the database, and are kept for long.", "Leave it out."),
]  # fmt: skip

_ACTIONS = re.compile(r"(?m)^\s*-?\s*uses:\s*([\w.-]+/[\w./-]+)@(?![0-9a-f]{40}\b)(\S+)")
_MAX_EACH = 25


def is_code(f: SourceFile) -> bool:
    return PurePosixPath(f.path).suffix.lower() in CODE


def find(files: list[SourceFile]) -> tuple[list[Finding], list[str]]:
    found: list[Finding] = []
    counts: dict[str, int] = {}
    compiled = [(r, re.compile(r.pattern), re.compile(r.unless) if r.unless else None) for r in RULES]
    for f in files:
        suffix = PurePosixPath(f.path).suffix.lower() or (".env" if f.name.startswith(".env") else "")
        if is_test(f.path):
            continue  # tests do dangerous things on purpose
        rules = [c for c in compiled if suffix in c[0].kinds]
        if rules:
            lines = f.text.splitlines()
            for rule, pattern, unless in rules:
                seen: set[int] = set()
                for m in pattern.finditer(f.text):
                    number = f.text.count("\n", 0, m.start() + len(m[0]) - len(m[0].lstrip())) + 1
                    line = lines[number - 1] if number <= len(lines) else ""
                    if (
                        number in seen
                        or len(line) > 2000
                        or _comment(line)
                        or (unless and unless.search(line))
                    ):
                        continue
                    seen.add(number)
                    counts[rule.title] = counts.get(rule.title, 0) + 1
                    if counts[rule.title] <= _MAX_EACH:
                        found.append(
                            Finding(
                                title=rule.title,
                                detail=rule.detail,
                                severity=rule.severity,
                                category=rule.category,
                                weakness=rule.weakness,
                                place=f.place(number),
                                evidence=mask(line.strip())[:300],
                                recommendation=rule.advice,
                                source="pattern",
                                part="code",
                            )
                        )
        if ".github/workflows/" in f"/{f.path}" and (loose := _ACTIONS.findall(f.text)):
            names = [f"{n}@{v}" for n, v in loose if not n.startswith(("actions/", "github/"))]
            if names:
                found.append(
                    Finding(
                        title="Build steps from others can change",
                        detail=f"These are named by a tag that their owner can move: {', '.join(names[:5])}.",
                        severity="low",
                        category="A08",
                        weakness="CWE-829",
                        place=f.path,
                        recommendation="Name the exact commit after the @.",
                        source="pattern",
                        part="code",
                    )
                )
    notes = [
        f"“{title}” was found {n} times. The first {_MAX_EACH} are shown."
        for title, n in counts.items()
        if n > _MAX_EACH
    ]
    return found, notes


def _comment(line: str) -> bool:
    return line.lstrip().startswith(("#", "//", "*", "/*", "<!--", "--"))
