import hashlib,json,copy,tempfile
from pathlib import Path
from agent_workplan import plan
from context_packet import select_packet,fingerprint
from receipt_check import audit
checks=[]
def check(name,ok):
 assert ok,name
 checks.append(name)
spec={"tasks":[{"id":"extract","depends_on":[],"requires":["read"],"cost":2},{"id":"summarize","depends_on":[],"requires":["read"],"cost":2},{"id":"report","depends_on":["extract","summarize"],"requires":["read"],"cost":1}],"workers":[{"id":"local","capabilities":["read"],"slots":2}],"accepted":[],"terminal":[],"running":{},"remaining_budget":5}
wave=plan(spec)
check("planner proposes two not authorization",wave["expected_task_ids"]==["extract","summarize"] and not wave["authorization_granted"])
digest=lambda b:hashlib.sha256(b).hexdigest()
row={"id":"source1","project_id":"sample","task_ids":["extract"],"sha256":digest(b"synthetic source"),"estimated_tokens":40,"priority":80,"kind":"evidence"}
packet={"project_id":"sample","task_id":"extract","budget":50,"required_ids":["source1"],"approved":{"source1":fingerprint(row)},"references":[row]}
selected=select_packet(packet)
check("only approved reference selected",selected["status"]=="PROPOSED" and selected["selected"][0]["id"]=="source1" and not selected["authorization_granted"])
cross=copy.deepcopy(packet);cross["task_id"]="summarize"
check("second task hold missing scoped context",select_packet(cross)["status"]=="HOLD" and not select_packet(cross)["selected"])
mutate=copy.deepcopy(packet);mutate["references"][0]["estimated_tokens"]=39
check("metadata drift held despite same artifact hash",select_packet(mutate)["status"]=="HOLD")
receipt={"task_id":"extract","attempt":1,"status":"accepted","sha256":digest(b"synthetic verified result")}
lines=[json.dumps(receipt)]
with tempfile.TemporaryDirectory() as t:
 root=Path(t); path=root/"answer.txt";path.write_bytes(b"synthetic verified result")
 whole=audit(lines,expected=wave["expected_task_ids"],artifact_manifest={"extract":"answer.txt"},artifact_root=t)
 check("whole-wave coverage cannot credit partial packet",whole["accepted"]==0 and whole["coverage"]["status"]=="MISMATCH")
 independently_scoped=["extract"]
 one=audit(lines,expected=independently_scoped,artifact_manifest={"extract":"answer.txt"},artifact_root=t)
 check("explicit one-task scoped receipt matches bytes",one["accepted"]==1 and one["artifact_verification"]["status"]=="MATCH")
 path.write_bytes(b"changed")
 altered=audit(lines,expected=independently_scoped,artifact_manifest={"extract":"answer.txt"},artifact_root=t)
 check("mutated result gets zero credit",altered["accepted"]==0)
nextspec=copy.deepcopy(spec);nextspec["accepted"]=["extract"];nextspec["remaining_budget"]=3
after=plan(nextspec)
check("dependent report blocked while summarize held",after["blocked"]["report"]=="WAIT_DEPENDENCY")
check("original graph untouched",spec["accepted"]==[] and spec["remaining_budget"]==5)
print(json.dumps({"checks":checks,"passed":len(checks),"synthetic_only":True,"dispatch":False,"model":False,"whole_wave":whole["coverage"],"verified_subset":one["accepted"],"report_blocked":after["blocked"]["report"]},indent=2))
