"""Combining public device-class claims and summarizing reception are separate tasks."""
from collections import defaultdict

# Only these SIG service categories are retained. No vendor UUIDs or service bytes.
SERVICES = {"1812":"\u8f93\u5165\u8bbe\u5907", "181a":"\u73af\u5883\u4f20\u611f\u5668", "184e":"\u4f4e\u529f\u8017\u97f3\u9891",
            "1850":"\u4f4e\u529f\u8017\u97f3\u9891", "1852":"\u97f3\u9891\u5e7f\u64ad", "fe2c":"\u5feb\u901f\u914d\u5bf9\u914d\u4ef6"}
APPEARANCES = {0x3c1:"\u952e\u76d8",0x3c2:"\u9f20\u6807",0x3c3:"\u6447\u6746",0x3c4:"\u6e38\u620f\u624b\u67c4",
               0x841:"\u626c\u58f0\u5668",0x941:"\u5165\u8033\u5f0f\u8033\u673a"}
PROTOCOLS = {"beacon":"iBeacon \u4fe1\u6807\u5e7f\u64ad","nearby":"Apple \u90bb\u8fd1\u5e7f\u64ad"}
SOURCES = {"company":"\u5382\u5546\u7f16\u53f7","appearance":"\u8bbe\u5907\u7c7b\u522b","service":"\u516c\u5f00\u670d\u52a1",
           "name":"\u4ea7\u54c1\u540d\u79f0\u63d0\u793a","pairing":"\u8033\u673a\u4ea7\u54c1\u4ee3\u7801","conflict":"\u76f8\u4e92\u77db\u76fe\u7684\u5e7f\u64ad"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS radio_facts(day TEXT,id TEXT,source TEXT,value TEXT,
 PRIMARY KEY(id,day,source,value)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS reception(day TEXT,id TEXT,windows INTEGER,seconds INTEGER,strong INTEGER,
 weak INTEGER,first_at INTEGER,last_at INTEGER,PRIMARY KEY(id,day)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS reception_day ON reception(day);
CREATE INDEX IF NOT EXISTS facts_day ON radio_facts(day);
"""


def normalize(value):
    value = str(value).lower()
    if len(value)==36 and value.startswith("0000") and value[8:]=="-0000-1000-8000-00805f9b34fb":
        value = value[4:8]
    return value if value in SERVICES else ""


def service_types(row):
    ids = [*row.get("services",()),row.get("service"),row.get("service_data_uuid")]
    return {SERVICES[k] for k in map(normalize,ids) if k}


def group(value):
    if value.startswith("AirPods") or value in ("\u5165\u8033\u5f0f\u8033\u673a","\u8033\u673a"):
        return "\u8033\u673a"
    if value in ("\u952e\u76d8","\u9f20\u6807","\u6e38\u620f\u624b\u67c4","\u6447\u6746"):
        return "\u8f93\u5165\u8bbe\u5907"
    return {"Apple Watch":"\u624b\u8868","iPhone":"\u624b\u673a","MacBook":"\u7535\u8111","iPad":"\u5e73\u677f",
            "\u626c\u58f0\u5668":"\u97f3\u9891\u63a5\u6536\u5668"}.get(value,value)


def combine(values):
    values = set(values)-{""}
    if "?" in values:
        return "?"
    if len(values)<2:
        return next(iter(values),"")
    families = {group(v) for v in values}
    if len(families)>1:
        return "?"
    specific = values-families
    if len(specific)>1 and families=={"\u8033\u673a"}:
        if any(v.startswith("AirPods") for v in specific):
            specific.discard("\u5165\u8033\u5f0f\u8033\u673a")
        if len(specific)>1:
            specific.discard("AirPods")
    return next(iter(specific)) if len(specific)==1 else "?"


def resolve(facts):
    brands = {value for source,value in facts if source=="company"}
    brand = combine(brands)
    direct = {value for source,value in facts if source not in ("company","service","protocol")}
    services = {value for source,value in facts if source=="service"}
    # Services describe capabilities. A watch can also act as an input device.
    category = combine(direct)
    if not category and len(services)==1:
        category = next(iter(services))
    if category=="?" or brand=="?":
        return brand,"?","conflict"
    if brand=="Apple" and category in ("\u624b\u673a","\u624b\u8868") and ("appearance",category) in facts:
        category = {"\u624b\u673a":"iPhone","\u624b\u8868":"Apple Watch"}[category]
    if brand and brand!="Apple" and (category in ("iPhone","Apple Watch","MacBook","iPad")
                                       or category.startswith("AirPods")):
        return "?","?","conflict"
    if not category:
        return brand,"","protocol" if any(k=="protocol" for k,_ in facts) else ""
    if not direct:
        return brand,category,"service"
    if any(src=="pairing" for src,_ in facts):
        return brand,category,"pairing"
    if brand=="Apple" and category in ("iPhone","Apple Watch") and any(k=="appearance" for k,_ in facts):
        return brand,category,"apple_gap"
    return brand,category,"appearance" if any(k=="appearance" for k,_ in facts) else "product_name"


def explain(facts):
    brand,category,_ = resolve(facts)
    sources = {k for k,_ in facts}
    services = {v for k,v in facts if k=="service"}
    supporting = {s for s,v in facts if s!="company" and group(v)==group(category)}
    if category in ("iPhone","Apple Watch","MacBook","iPad") or category.startswith("AirPods"):
        if brand=="Apple" and "pairing" not in sources:
            supporting.add("company")
    reasons = [SOURCES[k] for k in SOURCES if k in sources]
    protocols = sorted(v for k,v in facts if k=="protocol")
    reasons.extend(protocols)
    if category=="?":
        grade = "\u7ebf\u7d22\u51b2\u7a81\uff0c\u6682\u4e0d\u5224\u65ad\u7c7b\u578b"
    elif not category:
        grade = "\u5e7f\u64ad\u7528\u9014\u660e\u786e\uff0c\u673a\u578b\u672a\u77e5" if protocols else ("\u53ea\u80fd\u5224\u65ad\u5382\u5546" if brand else "\u7c7b\u578b\u4e0d\u660e")
    elif len(supporting)>=2:
        grade = "\u591a\u9879\u7ebf\u7d22\u543b\u5408"
    elif not sources-{"service","company","protocol"}:
        grade = "\u4ec5\u80fd\u5224\u65ad\u529f\u80fd"
    elif "pairing" in sources:
        grade = "\u6709\u4ea7\u54c1\u4ee3\u7801"
    else:
        grade = "\u5355\u9879\u7c7b\u578b\u7ebf\u7d22"
    if services:
        reasons.append("\u652f\u6301"+"\u3001".join(sorted(services)))
    return grade, "\u3001".join(reasons) or "\u6682\u65e0\u516c\u5f00\u7c7b\u522b\u4fe1\u606f"


def confidence(facts,windows):
    # Type support is separate from familiarity and signal strength.
    _,kind,basis = resolve(facts)
    if not kind or basis in ("conflict","service"):
        return "\u7c7b\u578b\u672a\u5b9a"
    if windows<3:
        return "\u6837\u672c\u5c11\uff0c\u4f4e\u53ef\u4fe1"
    if explain(facts)[0]=="\u591a\u9879\u7ebf\u7d22\u543b\u5408":
        return "\u7c7b\u578b\u53ef\u4fe1\u5ea6\u8f83\u9ad8"
    return "\u7c7b\u578b\u5f85\u6838\u5b9e"


def record(db,day,at,found):
    db.executemany("""INSERT INTO reception VALUES(?,?,1,?,?,?,?,?)
        ON CONFLICT(id,day) DO UPDATE SET windows=windows+1,seconds=seconds+excluded.seconds,
        strong=strong+excluded.strong,weak=weak+excluded.weak,last_at=excluded.last_at""",
        [(day,key,seconds,int(level>=-55),int(level<-72),at,at) for key,(level,seconds) in found.items()])


def save(db,day,key,facts):
    if not facts or not db.execute("SELECT 1 FROM profiles WHERE id=?", (key,)).fetchone():
        return
    db.executemany("INSERT OR IGNORE INTO radio_facts VALUES(?,?,?,?)",
                   [(day,key,source,value) for source,value in facts])
    combined = set(map(tuple,db.execute("SELECT source,value FROM radio_facts WHERE id=?", (key,))))
    db.execute("UPDATE profiles SET brand=?,category=?,evidence=? WHERE id=?",(*resolve(combined),key))


def period_facts(db,key,period):
    return set(map(tuple,db.execute("""SELECT source,value FROM radio_facts
                  WHERE id=? AND day>=? AND day<?""",(key,*period))))


def reception(db,key,period):
    n,seconds,strong,weak = db.execute("""SELECT sum(windows),sum(seconds),sum(strong),sum(weak)
        FROM reception WHERE id=? AND day>=? AND day<?""",(key,*period)).fetchone()
    if not n:
        return {}
    level = "\u591a\u4e3a\u5f3a\u4fe1\u53f7" if strong*2>n else "\u591a\u4e3a\u5f31\u4fe1\u53f7" if weak*2>n else "\u4fe1\u53f7\u4e2d\u7b49\u6216\u6709\u6ce2\u52a8"
    density = round(100*seconds/(8*n))
    rhythm = "\u63a5\u6536\u8f83\u8fde\u7eed" if density>=75 else "\u63a5\u6536\u65ad\u7eed" if density<=35 else "\u90e8\u5206\u65f6\u6bb5\u80fd\u6536\u5230"
    return dict(windows=n,coverage=density,description=level+"\uff0c"+rhythm)


def coverage(db,period):
    groups = defaultdict(set)
    for key,source,value in db.execute("""SELECT f.id,source,value FROM radio_facts f
        JOIN periods p USING(day,id) WHERE f.day>=? AND f.day<?""",period):
        groups[key].add((source,value))
    out = dict(typed=0,brand_only=0,conflict=0,capability=0,protocol=0)
    out["supported"] = 0
    counts = dict(db.execute("""SELECT id,sum(windows) FROM reception
                             WHERE day>=? AND day<? GROUP BY id""",period))
    for key,facts in groups.items():
        if confidence(facts,counts.get(key,0))=="\u7c7b\u578b\u53ef\u4fe1\u5ea6\u8f83\u9ad8":
            out["supported"] += 1
        brand,kind,basis = resolve(facts)
        if kind=="?":
            out["conflict"] += 1
        elif basis=="service":
            out["capability"] += 1
        elif kind:
            out["typed"] += 1
        elif any(src=="protocol" for src,_ in facts):
            out["protocol"] += 1
        elif brand:
            out["brand_only"] += 1
    return out
