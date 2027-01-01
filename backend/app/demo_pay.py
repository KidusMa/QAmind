"""The page of the demo bank that belongs to the design in samples/northbank-design.

It is built as designed, and has mistakes that can be switched on: `/pay` has a few, `/pay?mistakes=none` has none, and
`/pay?mistakes=button colour` has only that one.
"""

_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Send money</title>
<meta name="viewport" content="width=device-width"><style>
@font-face{font-family:Inter;src:url(/inter.woff2) format("woff2");font-weight:100 900}
*{box-sizing:border-box;margin:0}body{background:#f4f8f8;color:#0d1b1f;font:16px/24px Inter}
header{height:64px;background:#fff;display:flex;align-items:center;padding:0 32px;gap:8px}
header b{font:600 18px/24px Inter}
nav{margin-left:auto;display:flex;gap:28px;margin-right:42px;font:500 14px/20px Inter}
main{width:480px;margin:48px auto 0;background:#fff;border-radius:16px;padding:32px}
h1{font:700 28px/36px Inter}.sub{color:#51656b;margin-top:8px}
label{display:block;font:500 14px/20px Inter;margin-top:24px}
input{display:block;width:100%;height:48px;border:1px solid #c4d1d3;border-radius:8px;margin-top:6px;padding:0 15px;
font:16px/24px Inter;color:inherit;background:#fff}
.fee{display:flex;justify-content:space-between;margin-top:24px;font:14px/20px Inter;color:#51656b}
.fee b{font-weight:600;color:#0d1b1f}
button{display:block;width:100%;height:48px;border:0;border-radius:10px;background:#076a6c;color:#fff;
font:600 16px/24px Inter;margin-top:24px}
.cancel{display:block;text-align:center;font:500 14px/20px Inter;color:#076a6c;margin-top:16px}
@media(max-width:600px){header{height:56px;padding:0 16px}nav{display:none}
main{width:auto;margin:16px 16px 0;padding:20px}}
/*MORE*/</style>
<header><svg width="24" height="24" viewBox="0 0 24 24" fill="#076a6c" aria-label="Bank"><path d="M0 9.6 12 1.2 24 9.6z
M2.9 11.5h3.8v7.2H2.9zM10.1 11.5h3.8v7.2h-3.8zM17.3 11.5h3.8v7.2h-3.8zM0 20.2h24V23H0z"/></svg>
<b>Northbank</b><nav><span>Accounts</span><span>Payments</span></nav></header>
<main><h1>Send money</h1><p class="sub">Arrives in seconds, any day.</p>
<label for="to">To</label><input id="to" value="Ana Pereira">
<label for="amount">Amount</label><input id="amount" value="250.00">
<div class="fee"><span>Fee</span><b>$0.50</b></div><button>Continue</button><a class="cancel">Cancel</a></main></html>"""

_STYLES = {
    "button colour": "button{background:#0b7f82}",
    "button corners": "button{border-radius:4px}",
    "title size": "h1{font-size:25px}",
    "subtitle line height": ".sub{line-height:20px}",
    "label font": "label[for=amount]{font-family:'DejaVu Sans'}",
    "space above the first field": "label[for=to]{margin-top:12px}",
    "field height": "#to{height:40px}",
    "field out of line": "#amount{margin-left:8px;width:calc(100% - 8px)}",
    "fee weight": ".fee b{font-weight:400}",
    "page background": "body{background:#ffffff}main{border:1px solid #fff}",
    "button width on phones": "@media(max-width:600px){button{width:200px}}",
    "wide header on phones": "@media(max-width:600px){header{width:430px}}",
}
_WORDS = {
    "missing link": ('<a class="cancel">Cancel</a>', ""),
    "other words": ("Arrives in seconds, any day.", "Arrives in minutes, any day."),
    "late notice": (
        "</html>",
        """<script>setTimeout(()=>{const p=document.createElement('p');p.textContent='New: pay by phone number';
p.style.cssText='font:14px/20px Inter;margin-top:12px';document.querySelector('.fee').after(p)},400)</script></html>""",
    ),
}
MISTAKES = [*_STYLES, *_WORDS]
_SHOWN = [
    "button colour", "title size", "space above the first field", "field out of line", "button width on phones",
    "missing link",
]  # fmt: skip


def page(mistakes: str = "") -> str:
    chosen = [m for m in mistakes.split(",") if m in MISTAKES] if mistakes else _SHOWN
    html = _PAGE.replace("/*MORE*/", "".join(_STYLES[m] for m in chosen if m in _STYLES))
    for old, new in (_WORDS[m] for m in chosen if m in _WORDS):
        html = html.replace(old, new)
    return html
