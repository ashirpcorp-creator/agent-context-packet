"""Offline reference selection for a scoped agent handoff; never loads contents."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ID=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
HASH=re.compile(r"[a-f0-9]{64}\Z")
TOP={"project_id","task_id","budget","required_ids","approved","references"}
FIELDS={"id","project_id","task_ids","sha256","estimated_tokens","priority","kind"}
MAX_REFS=10_000
MAX_TAGS=128
MAX_BYTES=16_000_000

def ident(v):return isinstance(v,str) and ID.fullmatch(v) is not None
def digest(v):return isinstance(v,str) and HASH.fullmatch(v) is not None
def number(v,lo,hi):return type(v) is int and lo<=v<=hi
def identifiers(v,limit=MAX_REFS):
    return isinstance(v,list) and len(v)<=limit and all(ident(x) for x in v) and len(set(v))==len(v)

def fingerprint(row):
    return hashlib.sha256(json.dumps(row,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")).hexdigest()

def result(status,reason=None,selected=None,excluded=None,remaining=None):
    out={"status":status,"selected":selected or [],"excluded":excluded or {},
         "authorization_granted":False}
    if reason is not None:out["reason"]=reason
    if remaining is not None:out["remaining_budget"]=remaining
    return out

def select_packet(spec):
    """Select only matching, explicitly approved reference versions, within estimates."""
    if not isinstance(spec,dict) or set(spec)!=TOP:
        return result("INVALID","EXACT_FIELDS_REQUIRED")
    project,task,budget,required,approved,refs=(spec[k] for k in ("project_id","task_id","budget","required_ids","approved","references"))
    if (not ident(project) or not ident(task) or not number(budget,0,10_000_000)
        or not identifiers(required) or not isinstance(approved,dict) or len(approved)>MAX_REFS
        or not all(ident(k) and digest(v) for k,v in approved.items())
        or not isinstance(refs,list) or len(refs)>MAX_REFS):
        return result("INVALID","INVALID_SCOPE_OR_APPROVAL")
    indexed={}
    for row in refs:
        if (not isinstance(row,dict) or set(row)!=FIELDS or not ident(row["id"])
            or not ident(row["project_id"]) or not identifiers(row["task_ids"],MAX_TAGS)
            or not row["task_ids"] or not digest(row["sha256"])
            or not number(row["estimated_tokens"],1,1_000_000) or not number(row["priority"],0,100)
            or not isinstance(row["kind"],str) or row["kind"] not in ("context","evidence")):
            return result("INVALID","INVALID_REFERENCE")
        if row["id"] in indexed:return result("INVALID","DUPLICATE_REFERENCE_ID")
        indexed[row["id"]]=row
    excluded={k:0 for k in ("scope","unapproved","hash_mismatch","duplicate_digest","budget")}
    eligible={}
    for id,row in indexed.items():
        if row["project_id"]!=project or task not in row["task_ids"]:
            excluded["scope"]+=1
        elif id not in approved:
            excluded["unapproved"]+=1
        elif approved[id]!=fingerprint(row):
            excluded["hash_mismatch"]+=1
        else:
            eligible[id]=row
    kinds={}
    for row in eligible.values():
        old=kinds.setdefault(row["sha256"],row["kind"])
        if old!=row["kind"]:return result("HOLD","CONFLICTING_REFERENCE_CLASSIFICATION")
    if not set(required)<=eligible.keys():
        return result("HOLD","REQUIRED_REFERENCE_UNAVAILABLE")
    required_hashes=[eligible[id]["sha256"] for id in required]
    if len(set(required_hashes))!=len(required_hashes):
        return result("HOLD","AMBIGUOUS_REQUIRED_DUPLICATE")
    required_cost=sum(eligible[id]["estimated_tokens"] for id in required)
    if required_cost>budget:
        return result("HOLD","REQUIRED_REFERENCES_OVER_BUDGET")
    chosen=[];seen=set();remaining=budget
    def add(row):
        nonlocal remaining
        chosen.append({**{k:row[k] for k in ("id","sha256","estimated_tokens","kind")},"manifest_sha256":fingerprint(row)})
        seen.add(row["sha256"]);remaining-=row["estimated_tokens"]
    for id in sorted(required):add(eligible[id])
    for id in sorted(eligible.keys()-set(required),key=lambda id:(-eligible[id]["priority"],id)):
        row=eligible[id]
        if row["sha256"] in seen:
            excluded["duplicate_digest"]+=1
        elif row["estimated_tokens"]>remaining:
            excluded["budget"]+=1
        else:
            add(row)
    return result("PROPOSED",selected=chosen,excluded=excluded,remaining=remaining)

def unique(pairs):
    d={}
    for k,v in pairs:
        if k in d:raise ValueError("Duplicate JSON key")
        d[k]=v
    return d

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest",type=Path)
    p.add_argument("--manifest-sha256",help="Independently retained input manifest byte digest")
    args=p.parse_args(argv)
    try:
        with args.manifest.open("rb") as f:data=f.read(MAX_BYTES+1)
        if len(data)>MAX_BYTES:raise ValueError("Input too large")
        if args.manifest_sha256 is not None and (
            not digest(args.manifest_sha256) or hashlib.sha256(data).hexdigest()!=args.manifest_sha256
        ):
            out=result("INVALID","MANIFEST_DIGEST_MISMATCH")
        else:
            out=select_packet(json.loads(data.decode("utf-8"),object_pairs_hook=unique))
    except (OSError,ValueError,RecursionError,UnicodeError):
        print("Unable to read valid bounded UTF-8 JSON.",file=sys.stderr);return 2
    print(json.dumps(out,sort_keys=True))
    return {"PROPOSED":0,"HOLD":1,"INVALID":2}[out["status"]]

if __name__=="__main__":raise SystemExit(main())
