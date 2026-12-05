import json,re,sys
from pathlib import Path
RES=("cpu","memory","io")
MASK=("online","offline","present","possible")
def cpus(value):
    if value=="": return []
    out=[]
    for token in value.split(","):
        assert re.fullmatch(r"[0-9]+(?:-[0-9]+)?",token)
        parts=[int(x) for x in token.split("-")]
        start,end=parts[0],parts[-1]
        assert 0<=start<=end<=4095
        out.extend(range(start,end+1))
    assert len(set(out))==len(out)
    return sorted(out)
def rows(raw):
    if raw is None:return None
    result={}
    for line in raw.rstrip("|").split("|"):
        v=re.fullmatch(r"(some|full) avg10=([0-9]+\.[0-9]{2}) avg60=([0-9]+\.[0-9]{2}) avg300=([0-9]+\.[0-9]{2}) total=([0-9]+)",line)
        assert v is not None and v[1] not in result
        result[v[1]]=int(v[5])
    assert "some" in result
    return result
def crosscheck(before,after,cpu,psi,series):
    for mask in MASK:
        a,b=before["masks"][mask],after["masks"][mask]
        assert a==b,"CPU topology changed within collection"
        expected={"status":"unavailable"} if a is None else {"status":"observed","cpus":cpus(a)}
        assert cpu[mask]==expected,mask
    assert cpu["process_affinity"]=="not_assessed" and cpu["state_change"]=="none"
    s=[psi]+[sample["pressure"] for sample in series["samples"]]
    assert series["sample_count"]==len(series["samples"])==2 and series["requested_gap_ms"]==100
    assert series["workload_execution"]=="none"
    for res in RES:
        a,b=rows(before["pressure"][res]),rows(after["pressure"][res])
        assert (a is None)==(b is None),"PSI availability changed within collection"
        if a is None:
            assert all(p[res]=={"status":"unavailable"} for p in s)
            continue
        assert all(p[res]["status"]=="observed" for p in s)
        for field in ("some","full"):
            if res=="cpu" and field=="full":
                assert all(p[res][field]=={"status":"not_applicable"} for p in s)
                continue
            assert (field in a)==(field in b)
            if field not in a:
                assert all(p[res][field]=={"status":"unavailable"} for p in s)
                continue
            assert all(p[res][field]["status"]=="observed" for p in s)
            vals=[a[field]]+[int(p[res][field]["total_stall_us"]) for p in s]+[b[field]]
            assert vals==sorted(vals),(res,field)
    return {"status":"pass","cpuMasks":"independent-sysfs-match","psi":"bounded-by-guest-procfs","physicalClaim":False}
if __name__=="__main__":
    root=Path(sys.argv[1])
    read=lambda n:json.loads((root/(n+".json")).read_text())
    print(json.dumps(crosscheck(*map(read,("before","after","cpu-masks","pressure","pressure-series")))))
