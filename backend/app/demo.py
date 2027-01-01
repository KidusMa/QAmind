"""A small bank to try QAMind on: `docker compose --profile demo up -d`, then http://localhost:9000.

It keeps everything in memory, and it has mistakes on purpose. Not part of QAMind itself.
"""

from itertools import count
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from app import demo_pay

app = FastAPI(title="Demo bank", docs_url=None, redoc_url=None, openapi_url=None)

_TOKEN = "demo-token"
_PAYEES = [{"id": 1, "name": "Maria Santos"}, {"id": 2, "name": "Oak Street Dental"}]
_transfers = [{"id": 1, "payee_id": 1, "amount": 40.0, "fee": 0.5, "status": "sent", "reference": None}]
_ids = count(2)


class TransferIn(BaseModel):
    payee_id: int
    # Mistake: the limit is 5,000 EUR, and nothing here stops a larger amount.
    amount: float = Field(gt=0)
    reference: str | None = Field(None, max_length=140)


def _signed_in(authorization: str | None) -> None:
    if authorization != f"Bearer {_TOKEN}":
        raise HTTPException(401, "Sign in first.")


Token = Annotated[str | None, Header(alias="Authorization")]


@app.get("/api/payees")
def payees(authorization: Token = None):
    _signed_in(authorization)
    return _PAYEES


@app.get("/api/transfers")
def transfers(authorization: Token = None, limit: Annotated[int, Field(ge=1, le=100)] = 20):
    _signed_in(authorization)
    return _transfers[::-1][:limit]


@app.post("/api/transfers", status_code=201)
def send(body: TransferIn, authorization: Token = None):
    _signed_in(authorization)
    if all(p["id"] != body.payee_id for p in _PAYEES):
        raise HTTPException(422, "There is no such payee.")
    transfer = {"id": next(_ids), **body.model_dump(), "fee": 0.5, "status": "sent"}
    _transfers.append(transfer)
    del _transfers[:-500]
    return transfer


@app.get("/api/transfers/{transfer_id}")
def transfer(transfer_id: int):
    # Mistake: anyone can read a transfer without signing in.
    found = next((t for t in _transfers if t["id"] == transfer_id), None)
    if found is None:
        raise HTTPException(404, "There is no such transfer.")
    return found


_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Demo bank</title>
<meta name="viewport" content="width=device-width">
<style>
body{{font:16px/1.5 system-ui,sans-serif;max-width:26rem;margin:3rem auto;padding:0 1rem;color:#14212a;background:#f3f6f7}}
label{{display:block;margin:1rem 0 .3rem}}
input,select,button{{font:inherit;width:100%;box-sizing:border-box;padding:.6rem;border:1px solid #6b7f89;border-radius:8px}}
button{{margin-top:1.5rem;background:#0a5468;color:#fff}}
[role=alert]{{color:#a8281f}}
</style>{body}</html>"""


def _page(body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(_PAGE.format(body=body), status)


def _is_customer(request: Request) -> bool:
    return request.cookies.get("demo") == _TOKEN


async def _form(request: Request) -> dict[str, str]:
    return {k: str(v).strip() for k, v in (await request.form()).items()}


def _login(message: str = "") -> HTMLResponse:
    alert = f'<p role="alert">{message}</p>' if message else ""
    return _page(
        f"""<h1>Sign in</h1>{alert}<form method="post" action="/login">
<label for="u">Email</label><input id="u" name="email">
<label for="p">Password</label><input id="p" name="password" type="password">
<button>Sign in</button></form>"""
    )


def _send_form(message: str = "") -> HTMLResponse:
    alert = f'<p role="alert">{message}</p>' if message else ""
    options = "".join(f'<option value="{p["id"]}">{p["name"]}</option>' for p in _PAYEES)
    return _page(
        f"""<h1>Send money</h1>{alert}<form method="post" action="/send">
<label for="t">Payee</label><select id="t" name="payee">{options}</select>
<label for="a">Amount</label><input id="a" name="amount" inputmode="decimal">
<button>Send</button></form>"""
    )


@app.get("/")
def home(request: Request):
    return _send_form() if _is_customer(request) else _login()


@app.post("/login")
async def login(request: Request):
    form = await _form(request)
    if form.get("email") != "ana@example.com" or form.get("password") != "demo-password":
        return _login("The email or password is wrong.")
    reply = _send_form()
    reply.set_cookie("demo", _TOKEN, httponly=True, samesite="lax")
    return reply


@app.post("/send")
async def send_money(request: Request):
    if not _is_customer(request):
        return _login("Sign in first.")
    form = await _form(request)
    try:
        amount = float(form.get("amount", ""))
    except ValueError:
        return _send_form("Enter an amount.")
    if not 0 < amount <= 5000:
        return _send_form("The amount must be between 0.01 and 5,000 EUR.")
    name = next((p["name"] for p in _PAYEES if str(p["id"]) == form.get("payee")), "")
    # Mistake: the fee of 0.50 EUR is not mentioned.
    return _page(
        f'<h1>Transfer sent</h1><p>{name} receives {amount:,.2f} EUR.</p><a href="/">Send another</a>'
    )


@app.get("/pay")
def pay(mistakes: str = "") -> HTMLResponse:
    return HTMLResponse(demo_pay.page(mistakes))


@app.get("/inter.woff2")
def font() -> FileResponse:
    return FileResponse(Path(__file__).parent / "demo_files" / "inter.woff2", media_type="font/woff2")
