"""BB-Metallwerk: Materialdatenbank, Kalkulation, Angebotsentwurf (PDF), E-Mail-Entwurf.
Es gibt KEINE Standardpreise: fehlende Preise werden als offen gemeldet, nie geschätzt."""
from __future__ import annotations

import email.message
import time
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from ..config import Settings
from ..db import Database
from ..security import Risk, resolve_in_roots
from .documents import write_pdf
from .registry import Executor, Tool

CENT = Decimal("0.01")


def _d(v, what: str) -> Decimal:
    try:
        return Decimal(str(v).replace(",", "."))
    except InvalidOperation:
        raise ValueError(f"Ungültiger Zahlenwert für {what}: {v!r}")


def eur(x: Decimal) -> str:
    s = f"{x:,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def calculate(db: Database, positions: list[dict], mwst: float | str = 19) -> dict:
    rate = _d(mwst, "mwst")
    lines, open_items, net = [], [], Decimal("0")
    for i, p in enumerate(positions, 1):
        qty = _d(p.get("qty", 0), "qty")
        price = p.get("unit_price_net")
        unit = p.get("unit", "")
        if price is None and p.get("material"):
            m = db._all("SELECT * FROM materials WHERE lower(name)=lower(?)", (p["material"],))
            if m:
                price, unit = m[0]["price_net"], unit or m[0]["unit"]
        text = p.get("text") or p.get("material") or f"Position {i}"
        if price is None:
            open_items.append({"pos": i, "text": text, "grund": "Preis fehlt (Materialdatenbank oder unit_price_net angeben)"})
            continue
        price = _d(price, "unit_price_net")
        total = (qty * price).quantize(CENT, ROUND_HALF_UP)
        net += total
        lines.append({"pos": i, "text": text, "qty": str(qty), "unit": unit, "unit_price_net": str(price.quantize(CENT)), "total_net": str(total)})
    vat = (net * rate / 100).quantize(CENT, ROUND_HALF_UP)
    return {"lines": lines, "open_items": open_items, "netto": str(net), "mwst_satz": str(rate),
            "mwst": str(vat), "brutto": str(net + vat), "vollstaendig": not open_items}


def register_business(ex: Executor, settings: Settings, db: Database) -> None:
    roots = settings.allowed_roots
    db._exec("CREATE TABLE IF NOT EXISTS materials(name TEXT PRIMARY KEY, unit TEXT, price_net TEXT, note TEXT, ts REAL)")

    def material_set(name: str, unit: str, price_net: str, note: str = "") -> dict:
        _d(price_net, "price_net")
        db._exec("INSERT OR REPLACE INTO materials VALUES(?,?,?,?,?)", (name, unit, str(price_net).replace(",", "."), note, time.time()))
        return {"name": name}

    def material_list() -> dict:
        return {"materialien": db._all("SELECT name,unit,price_net,note FROM materials ORDER BY name")}

    def kalkulation(positions: list, mwst: float = 19) -> dict:
        return calculate(db, positions, mwst)

    def angebot_pdf(path: str, kunde: str, positions: list, mwst: float = 19, betreff: str = "Angebot") -> dict:
        c = calculate(db, positions, mwst)
        if not c["vollstaendig"]:
            raise ValueError(f"Angebot unvollständig, Preise fehlen: {c['open_items']}")
        p = resolve_in_roots(path, roots)
        if p.exists():
            raise FileExistsError(f"Existiert bereits: {p.name}")
        body = [f"Kunde: {kunde}", "ENTWURF – Preise, Maße und Umfang vor Versand prüfen. Keine Statik-/Fertigungsfreigabe."]
        for l in c["lines"]:
            body.append(f"{l['pos']}. {l['text']} – {l['qty']} {l['unit']} × {eur(Decimal(l['unit_price_net']))} = {eur(Decimal(l['total_net']))}")
        body += [f"Netto: {eur(Decimal(c['netto']))}", f"Umsatzsteuer {c['mwst_satz']} %: {eur(Decimal(c['mwst']))}",
                 f"Brutto: {eur(Decimal(c['brutto']))}"]
        p.parent.mkdir(parents=True, exist_ok=True)
        write_pdf(p, betreff, body)
        return {"path": str(p), "netto": c["netto"], "mwst": c["mwst"], "brutto": c["brutto"]}

    def email_draft(path: str, to: str, subject: str, body: str) -> dict:
        """Legt nur einen Entwurf (.eml) an – es wird NICHTS versendet."""
        p = resolve_in_roots(path, roots)
        if p.suffix.lower() != ".eml" or p.exists():
            raise ValueError("Pfad muss auf .eml enden und darf nicht existieren")
        m = email.message.EmailMessage()
        m["To"], m["Subject"] = to, subject
        m["X-Unsent"] = "1"  # Thunderbird/Outlook öffnen als Entwurf
        m.set_content(body)
        p.write_bytes(bytes(m))
        return {"path": str(p), "hinweis": "Entwurf – nicht gesendet"}

    s = {"type": "string"}
    pos = {"type": "array", "items": {"type": "object", "properties": {
        "text": s, "material": s, "qty": {"type": "number"}, "unit": s, "unit_price_net": {"type": "string"}}}}
    o = lambda props, req: {"type": "object", "properties": props, "required": req}  # noqa: E731
    for t in [
        Tool("material_set", "Material mit Nettopreis in die Datenbank eintragen.", o({"name": s, "unit": s, "price_net": s, "note": s}, ["name", "unit", "price_net"]), Risk.WRITE, material_set),
        Tool("material_list", "Materialdatenbank anzeigen.", o({}, []), Risk.READ, material_list),
        Tool("kalkulation", "Berechnet Netto/USt/Brutto. Fehlende Preise werden als offen gemeldet.", o({"positions": pos, "mwst": {"type": "number"}}, ["positions"]), Risk.READ, kalkulation),
        Tool("angebot_pdf", "Erstellt einen Angebots-ENTWURF als neues PDF (nur mit vollständigen Preisen).", o({"path": s, "kunde": s, "positions": pos, "mwst": {"type": "number"}, "betreff": s}, ["path", "kunde", "positions"]), Risk.WRITE, angebot_pdf),
        Tool("email_draft", "Legt einen E-Mail-Entwurf als .eml an (kein Versand).", o({"path": s, "to": s, "subject": s, "body": s}, ["path", "to", "subject", "body"]), Risk.WRITE, email_draft),
    ]:
        ex.register(t)
