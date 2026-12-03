import argparse
from collections import Counter
from dataclasses import dataclass, field
import json
from pathlib import Path
import random
import re
import sqlite3
import subprocess
from time import perf_counter

ROOT = Path(__file__).resolve().parent
SCHEMA = ("Tables: customers(id, region); products(id, category, price); "
          "orders(id, customer_id, day); items(order_id, product_id, quantity). "
          "Foreign keys: orders.customer_id=customers.id; items.order_id=orders.id; "
          "items.product_id=products.id. day is ISO date, price is unit price. "
          "Revenue=items.quantity*products.price. Apply only filters explicitly requested. "
          "Use only the necessary tables and return only the requested columns.")


def make_database(seed=19):
    rng = random.Random(seed)
    db = sqlite3.connect(":memory:")
    db.executescript("""
    CREATE TABLE customers(id INTEGER PRIMARY KEY, region TEXT);
    CREATE TABLE products(id INTEGER PRIMARY KEY, category TEXT, price INTEGER);
    CREATE TABLE orders(id INTEGER PRIMARY KEY, customer_id INTEGER, day TEXT);
    CREATE TABLE items(order_id INTEGER, product_id INTEGER, quantity INTEGER);
    """)
    db.executemany("INSERT INTO customers VALUES (?,?)",
                   [(i, rng.choice(("North","South","West"))) for i in range(1,31)])
    db.executemany("INSERT INTO products VALUES (?,?,?)",
                   [(i, ("Books","Electronics","Office")[i%3], 4+i*3) for i in range(1,10)])
    db.executemany("INSERT INTO orders VALUES (?,?,?)",
                   [(i, rng.randint(1,30), f"2024-{rng.randint(1,3):02}-{rng.randint(1,28):02}")
                    for i in range(1,181)])
    db.executemany("INSERT INTO items VALUES (?,?,?)",
                   [(i, rng.randint(1,9), rng.randint(1,6)) for i in range(1,181)
                    for _ in range(rng.randint(1,3))])
    db.commit()
    db.execute("PRAGMA query_only=ON")
    return db


def execute(db, sql):
    if not re.match(r"^\s*(SELECT|WITH)\b", sql, re.I):
        raise ValueError("Only SELECT or WITH queries are allowed")
    # Only reads, SELECTs, recursive CTEs and built-in functions are permitted.
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
    def authorize(action, arg1, arg2, *_):
        if action not in allowed or (action == sqlite3.SQLITE_FUNCTION and arg2 == "load_extension"):
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    steps = 0
    def progress():
        nonlocal steps
        steps += 1000
        return int(steps > 500_000)
    db.set_authorizer(authorize)
    db.set_progress_handler(progress,1000)
    try:
        cursor = db.execute(sql)
        rows = cursor.fetchmany(501)
        if len(rows) > 500:
            raise ValueError("Query exceeded the 500-row output limit")
        return {"columns":[d[0] for d in cursor.description], "rows":[list(row) for row in rows]}
    finally:
        db.set_progress_handler(None,0)
        db.set_authorizer(None)


def rows_equal(a,b):
    def normalize(row):
        return tuple(round(v,6) if isinstance(v,float) else v for v in row)
    same = Counter(map(normalize,a["rows"])) == Counter(map(normalize,b["rows"]))
    if "witness" in a or "witness" in b:
        return same and "witness" in a and "witness" in b and rows_equal(a["witness"],b["witness"])
    return same


def extract_sql(raw):
    cleaned = raw.split("[end of text]",1)[0].strip()
    fence = re.search(r"```(?:sql)?\s*(.*?)```",cleaned,re.S | re.I)
    if fence:
        cleaned = fence.group(1).strip()
    if not re.match(r"^(SELECT|WITH)\b",cleaned,re.I):
        raise ValueError("Model output was not a SQL statement")
    return cleaned


@dataclass
class LocalModel:
    executable: Path
    weights: Path
    calls: int = field(default=0,init=False)

    def ask(self, role, instruction, question):
        prompt = ("<|im_start|>system\n" + instruction + "<|im_end|>\n"
                  "<|im_start|>user\n" + question + "<|im_end|>\n<|im_start|>assistant\n")
        args = [str(self.executable.resolve()),"-m",str(self.weights.resolve()),"-t","4","-c","2048",
                "-n","144","--temp","0","--no-conversation","--no-display-prompt","-p",prompt]
        self.calls += 1
        run = subprocess.run(args,capture_output=True,text=True,encoding="utf-8",
                             errors="replace",timeout=60,check=True)
        return run.stdout.split("[end of text]",1)[0].strip()


class Analyst:
    def __init__(self, db, model, witness=None):
        self.db, self.model = db, model
        self.witness = witness

    def execute_both(self, sql):
        result = execute(self.db,sql)
        if self.witness is not None:
            result["witness"] = execute(self.witness,sql)
        return result

    def propose(self, role, question, context, trace):
        instructions = {
            "analyst":"Translate the question and any plan into one SQLite SELECT query.",
            "verifier":"Independently solve the question as a database auditor. Check aggregation, duplicate rows, and filters.",
            "repair":"Resolve the disagreement using execution feedback. Correct any SQL errors or aggregation mistakes.",
        }
        output = self.model.ask(role,instructions[role]+" Return only one SQLite SELECT query, no explanation. "
                                + SCHEMA,question + "\n" + context)
        entry = {"role":role,"response":output}
        trace.append(entry)
        try:
            sql = extract_sql(output)
            result = self.execute_both(sql)
            entry.update(sql=sql,rows=len(result["rows"]),preview=result["rows"][:5])
            return result
        except (ValueError,sqlite3.Error) as error:
            entry["error"] = str(error)
            return None

    def run(self, question, mode):
        if mode not in ("single","team","verified"):
            raise ValueError("Unknown workflow")
        trace = []
        plan = ""
        if mode != "single":
            plan = self.model.ask("planner","Plan the requested SQL analysis in one sentence. "
                                  "Identify joins and aggregation. "+SCHEMA,question)
            trace.append({"role":"planner","response":plan})
        primary = self.propose("analyst",question,plan,trace)
        if mode != "verified":
            return {"result":primary,"verified":False,"trace":trace}
        # Independent verifier receives the original question, not the analyst's SQL or plan.
        independent = self.propose("verifier",question,"",trace)
        if primary is not None and independent is not None and rows_equal(primary,independent):
            return {"result":primary,"verified":True,"trace":trace}
        context = "Two attempts disagreed or failed. Review their SQL and execution feedback: " + json.dumps(trace[-2:])
        repaired = self.propose("repair",question,context,trace)
        agreement = (repaired is not None and independent is not None and rows_equal(repaired,independent))
        return {"result":repaired if agreement else None,"verified":agreement,"trace":trace}


def report(result):
    if result["result"] is None:
        return {"status":"review required","table":None,"chart":None,"trace":result["trace"]}
    table = result["result"]
    chart = None
    if (len(table["columns"]) == 2 and 0 < len(table["rows"]) <= 15
        and all(isinstance(r[1],(int,float)) for r in table["rows"])):
        chart = {"type":"bar","labels":[str(r[0]) for r in table["rows"]],
                 "values":[r[1] for r in table["rows"]]}
    return {"status":"verified agreement" if result["verified"] else "unverified query result",
            "table":table,"chart":chart,"trace":result["trace"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("question")
    parser.add_argument("--exe",type=Path,required=True)
    parser.add_argument("--model",type=Path,required=True)
    parser.add_argument("--mode",choices=["single","team","verified"],default="verified")
    args = parser.parse_args()
    output = Analyst(make_database(),LocalModel(args.exe,args.model),make_database(71)).run(args.question,args.mode)
    print(json.dumps(report(output),indent=2))
