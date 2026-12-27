import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from context_packet import select_packet
import hashlib
def fingerprint(row):
    return hashlib.sha256(json.dumps(row,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")).hexdigest()

def ref(id,project="p",tasks=("t",),cost=2,priority=1,digest=None,kind="evidence"):
    import hashlib
    return {"id":id,"project_id":project,"task_ids":list(tasks),"sha256":digest or hashlib.sha256(id.encode()).hexdigest(),"estimated_tokens":cost,"priority":priority,"kind":kind}
def spec(refs=None,budget=10,required=()):
    refs=refs if refs is not None else [ref("a"),ref("b")]
    return {"project_id":"p","task_id":"t","budget":budget,"required_ids":list(required),
            "approved":{x["id"]:fingerprint(x) for x in refs},"references":refs}
def ids(result):return [x["id"] for x in result["selected"]]

class PacketTests(unittest.TestCase):
    def test_scope_and_hash(self):
        x=spec([ref("a"),ref("b",project="other"),ref("c",tasks=("different",)),ref("d")])
        del x["approved"]["d"]
        r=select_packet(x)
        self.assertEqual(r["status"],"PROPOSED");self.assertEqual(ids(r),["a"])
        self.assertEqual(r["excluded"]["scope"],2);self.assertEqual(r["excluded"]["unapproved"],1)
        self.assertFalse(r["authorization_granted"])
    def test_hash_changed(self):
        x=spec();x["references"][0]["sha256"]="a"*64
        r=select_packet(x);self.assertEqual(ids(r),["b"]);self.assertEqual(r["excluded"]["hash_mismatch"],1)
    def test_scope_metadata_tamper(self):
        x=spec([ref("a",project="other")]);x["references"][0]["project_id"]="p"
        r=select_packet(x);self.assertEqual(ids(r),[]);self.assertEqual(r["excluded"]["hash_mismatch"],1)
    def test_kind_conflict_holds(self):
        x=spec([ref("a",kind="context",digest="a"*64),ref("b",kind="evidence",digest="a"*64)])
        self.assertEqual(select_packet(x)["status"],"HOLD")
    def test_required_budget_no_partial(self):
        r=select_packet(spec([ref("a",cost=6),ref("b",cost=6)],10,("a","b")))
        self.assertEqual(r["status"],"HOLD");self.assertEqual(ids(r),[])
    def test_required_scope_mismatch(self):
        r=select_packet(spec([ref("a",project="other")],10,("a",)))
        self.assertEqual(r["status"],"HOLD");self.assertEqual(ids(r),[])
    def test_required_approval_missing(self):
        x=spec(required=("a",));del x["approved"]["a"]
        self.assertEqual(select_packet(x)["status"],"HOLD")
    def test_required_digest_mismatch(self):
        x=spec(required=("a",));x["approved"]["a"]="a"*64
        self.assertEqual(select_packet(x)["status"],"HOLD")
    def test_required_nonexistent(self):
        x=spec(required=("missing",))
        self.assertEqual(select_packet(x)["status"],"HOLD")
    def test_required_first_and_priority(self):
        x=spec([ref("a",cost=3,priority=1),ref("b",cost=5,priority=5),ref("c",cost=2,priority=2)],5,("a",))
        r=select_packet(x);self.assertEqual(ids(r),["a","c"]);self.assertEqual(r["remaining_budget"],0)
    def test_optional_duplicate_digest(self):
        x=spec([ref("a",digest="a"*64),ref("b",digest="a"*64)])
        r=select_packet(x);self.assertEqual(ids(r),["a"]);self.assertEqual(r["excluded"]["duplicate_digest"],1)
    def test_required_duplicate_digest_hold(self):
        x=spec([ref("a",digest="a"*64),ref("b",digest="a"*64)],10,("a","b"))
        self.assertEqual(select_packet(x)["status"],"HOLD")
    def test_evidence_label_preserved(self):
        x=spec([ref("a",kind="context"),ref("b",kind="evidence")])
        r=select_packet(x);self.assertEqual([v["kind"] for v in r["selected"]],["context","evidence"])
        self.assertFalse(r["authorization_granted"])
        self.assertEqual(set(r["selected"][0]),{"id","sha256","estimated_tokens","kind","manifest_sha256"})
    def test_bad_duplicate_reference_id(self):
        x=spec([ref("a"),ref("a")]);self.assertEqual(select_packet(x)["status"],"INVALID")
    def test_wrong_numbers_fail(self):
        for value in (True,-1,2.3,10**9):
            x=spec();x["budget"]=value;self.assertEqual(select_packet(x)["status"],"INVALID")
        for key,value in (("estimated_tokens",0),("estimated_tokens",True),("priority",True),("priority",101)):
            x=spec();x["references"][0][key]=value;self.assertEqual(select_packet(x)["status"],"INVALID")
    def test_exact_fields_exclude_raw_content(self):
        x=spec();x["references"][0]["body"]="raw";r=select_packet(x)
        self.assertEqual(r["status"],"INVALID");self.assertEqual(ids(r),[])
    def test_invalid_approval_mapping(self):
        for a in (None,[],{"a":"wrong"}):
            x=spec();x["approved"]=a;self.assertEqual(select_packet(x)["status"],"INVALID")
    def test_budget_zero_no_optional(self):
        r=select_packet(spec(budget=0));self.assertEqual(r["status"],"PROPOSED");self.assertEqual(ids(r),[])
    def test_no_mutation_determinism(self):
        x=spec([ref("b"),ref("a")]);original=copy.deepcopy(x);r=select_packet(x)
        self.assertEqual(x,original)
        x["references"].reverse();self.assertEqual(select_packet(x),r)
    def test_invalid_task_list(self):
        x=spec();x["references"][0]["task_ids"]=["t","t"];self.assertEqual(select_packet(x)["status"],"INVALID")
    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"input.json";p.write_text(json.dumps(spec()),encoding="utf-8")
            cmd=[sys.executable,str(Path(__file__).with_name("context_packet.py")),str(p)]
            r=subprocess.run(cmd,capture_output=True,text=True)
            self.assertEqual(r.returncode,0);self.assertEqual(ids(json.loads(r.stdout)),["a","b"])
            p.write_text('{"project_id":"p","project_id":"q"}')
            r=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(r.returncode,2)
