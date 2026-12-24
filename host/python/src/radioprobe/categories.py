"""Reduce public GAP fields to product families. Never retain advertised names or payloads."""
import re

from .advertising import decode_ad
from .evidence import normalize

# Public proximity-pairing product values, in wire order.
AIRPODS = {
    "0220": "AirPods 1", "0f20": "AirPods 2", "1320": "AirPods 3",
    "1920": "AirPods 4", "1b20": "AirPods 4 ANC", "0a20": "AirPods Max",
    "1f20": "AirPods Max USB-C", "0e20": "AirPods Pro", "1420": "AirPods Pro 2",
    "2420": "AirPods Pro 2",
}
PRODUCTS = {"iphone": "iPhone", "apple watch": "Apple Watch", "ipad": "iPad",
            "macbook": "MacBook", "airpods": "AirPods"}
APPEARANCE = {1:"iPhone", 3:"Apple Watch"}


def pairing_family(company_data):
    """Accept only a complete, recognized product announcement."""
    if not company_data.startswith("4c0007") or len(company_data)<14:
        return ""
    length = int(company_data[6:8],16)
    if length not in (18,25) or len(company_data)!=2*(4+length):
        return ""
    return AIRPODS.get(company_data[10:14],"")


def compact(rows):
    """Fold separate legacy advertisement and response rows by their existing scan tag."""
    groups = {}
    for row in rows:
        item = groups.setdefault(row["tag"], dict(tag=row["tag"],company_id=-1,appearance=-1))
        for data in (row.get("adv_hex",""),row.get("rsp_hex","")):
            try:
                fields = decode_ad(data)
            except (ValueError,TypeError):
                continue
            for field in fields:
                if field.get("malformed"):
                    continue
                for k in ("company_id","appearance"):
                    if k in field:
                        item[k] = field[k] if item[k] in (-1,field[k]) else -2
                if "company_id" in field:
                    value = field["hex"]
                    # Classify only the public frame family. Ignore the contents.
                    if value.startswith("4c0010") and len(value)>=10 and int(value[6:8],16)*2+8==len(value):
                        item.setdefault("protocols",set()).add("nearby")
                    if value.startswith("4c000215") and len(value)==50:
                        item.setdefault("protocols",set()).add("beacon")
                    product = pairing_family(value)
                    if product:
                        item["product"] = product if item.get("product",product)==product else "?"
                if field.get("name"):
                    item["name_hex"] = field["hex"]
                    item.setdefault("names",set()).add(field["hex"])
                # A solicitation asks for a service. Only offerings are evidence.
                ids = field.get("uuids",[]) if field.get("type") in range(2,8) else []
                for raw in (*ids,field.get("service_uuid")):
                    service = normalize(raw)
                    if service:
                        item.setdefault("services",set()).add(service)
    return list(groups.values())


def family(row):
    if row.get("company_id",-1) not in (-1,76):
        return "", ""
    try:
        name = bytes.fromhex(row.get("name_hex","")).decode("utf8","ignore").casefold()
    except (TypeError,ValueError):
        name = ""
    matches = {value for term,value in PRODUCTS.items()
               if re.search(r"(?<![a-z])"+re.escape(term)+r"(?![a-z])",name)}
    appearance = row.get("appearance",-1)
    category = appearance >> 6 if isinstance(appearance,int) else -1
    product = row.get("product","") if row.get("company_id")==76 else ""
    if product in AIRPODS.values():
        matches.add("AirPods")
    if row.get("company_id")==76 and category in APPEARANCE:
        matches.add(APPEARANCE[category])
    if len(matches)>1 or product=="?":
        return "?","conflict"
    if not matches:
        return "",""
    kind = matches.pop()
    if category in (1,2,3,15,33,37) and category not in {
            "iPhone":(1,), "iPad":(2,), "MacBook":(2,), "Apple Watch":(3,), "AirPods":(33,37)}[kind]:
        return "?","conflict"
    if product in AIRPODS.values():
        return product,"pairing"
    return kind,("apple_gap" if row.get("company_id")==76 and category in APPEARANCE else "product_name")
