import sqlite3
import unittest
from analyst import Analyst, execute, make_database, rows_equal, report
from report import render


class Stub:
    def __init__(self,responses):
        self.responses=iter(responses)
    def ask(self,*_):
        return next(self.responses)


class Tests(unittest.TestCase):
    def test_reads_and_blocks_mutations(self):
        db=make_database()
        self.assertEqual(execute(db,"SELECT count(*) FROM customers")["rows"],[[30]])
        with self.assertRaises(ValueError):
            execute(db,"DELETE FROM customers")
        with self.assertRaises(sqlite3.Error):
            execute(db,"WITH q AS (SELECT 1) DELETE FROM customers")

    def test_row_comparison_preserves_duplicates(self):
        self.assertFalse(rows_equal({"rows":[[1],[1]]},{"rows":[[1]]}))

    def test_verification_and_repair(self):
        replies=["count","SELECT count(*) FROM orders","SELECT count(*) FROM customers",
                 "SELECT count(*) FROM customers"]
        value=Analyst(make_database(),Stub(replies)).run("How many customers?","verified")
        self.assertTrue(value["verified"])
        self.assertEqual(value["result"]["rows"],[[30]])
        self.assertEqual(len(value["trace"]),4)

    def test_unresolved_disagreement_abstains(self):
        replies=["count","SELECT count(*) FROM orders","SELECT count(*) FROM customers",
                 "SELECT count(*) FROM products"]
        value=Analyst(make_database(),Stub(replies)).run("How many customers?","verified")
        self.assertEqual(report(value)["status"],"review required")

    def test_chart_contains_executed_values(self):
        result={"result":{"columns":["region","orders"],"rows":[["North",60]]},
                "verified":True,"trace":[]}
        self.assertEqual(report(result)["chart"]["values"],[60])

    def test_witness_dependent_disagreement_and_html_escaping(self):
        a = {"rows":[[1]],"witness":{"rows":[[2]]}}
        b = {"rows":[[1]],"witness":{"rows":[[3]]}}
        self.assertFalse(rows_equal(a,b))
        page = render("<script>",{"result":None,"verified":False,
                                  "trace":[{"role":"planner","response":"<tag>"}]})
        self.assertIn("&lt;script&gt;",page)
        self.assertIn("&lt;tag&gt;",page)
        self.assertNotIn("<script>",page)
