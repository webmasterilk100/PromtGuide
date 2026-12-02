"""Schedule upcoming Prompt Guide packages for the three authorized channels."""
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Istanbul")
SERVICES = ("instagram", "tiktok", "youtube")

def query(document, variables=None):
    body = json.dumps({"query": document, "variables": variables or {}}).encode()
    req = urllib.request.Request("https://api.buffer.com", data=body, headers={
        "Content-Type": "application/json", "Authorization": "Bearer " + os.environ["BUFFER_API_KEY"].strip()})
    with urllib.request.urlopen(req, timeout=60) as response:
        result = json.load(response)
    if result.get("errors"):
        raise ValueError([e["message"] for e in result["errors"]])
    return result["data"]

def upload(path):
    raw = os.environ["CLOUDINARY_URL"].strip().removeprefix("export ").strip().removeprefix("CLOUDINARY_URL=").strip().strip(chr(34)+chr(39))
    u = urllib.parse.urlsplit(raw)
    if not re.fullmatch("[a-zA-Z0-9_-]+", u.hostname or ""):
        raise ValueError("Invalid Cloudinary configuration")
    public_id = "prompt-guide/" + path.stem + "-" + hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    params = {"public_id":public_id, "timestamp":str(int(time.time()))}
    signature = hashlib.sha1(("&".join(k+"="+v for k,v in sorted(params.items())) + urllib.parse.unquote(u.password)).encode()).hexdigest()
    args = ["curl","--silent","--show-error","--fail","--max-time","120","-F","file=@"+str(path)]
    for k,v in dict(params, api_key=urllib.parse.unquote(u.username), signature=signature).items():
        args.extend(["--form-string", k+"="+v])
    args.append("https://api.cloudinary.com/v1_1/"+u.hostname+"/video/upload")
    proc = subprocess.run(args, capture_output=True)
    if proc.returncode:
        raise RuntimeError("Cloudinary upload failed; curl status "+str(proc.returncode))
    return json.loads(proc.stdout)["secure_url"]

def audit_queue(now, oid, channels):
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    bounds = [json.dumps((start + dt.timedelta(days=n)).isoformat()) for n in (-1, 2)]
    window = "dueAt:{start:" + bounds[0] + ",end:" + bounds[1] + "}"
    result = query("{posts(first:100,input:{organizationId:" + oid + ",filter:{" + window +
                   "}}){pageInfo{hasNextPage} edges{node{id text status dueAt sentAt channelId}}}}")["posts"]
    if result["pageInfo"]["hasNextPage"]:
        raise ValueError("Queue inspection incomplete")
    services = {cid: service for service, cid in channels.items()}
    conflicts = set()
    for edge in result["edges"]:
        row = edge["node"]
        service = services.get(row["channelId"])
        if not service or not row.get("dueAt"):
            continue
        due = dt.datetime.fromisoformat(row["dueAt"].replace("Z", "+00:00")).astimezone(TZ)
        path = Path(due.strftime("%Y-%m-%d-%H.json"))
        matches = False
        if path.is_file():
            data = json.loads(path.read_text())
            matches = row["text"] == "\n\n".join(data[k] for k in ("title", "intro", "prompt"))
        print("queue", due.isoformat(), service, row["status"], "actual", row["sentAt"],
              "caption-match", matches, flush=True)
        if due >= start and due.hour in (8, 18, 20) and row["status"] in ("scheduled", "sent"):
            conflicts.add((due.date(), service))
    print("Legacy slot conflicts:", len(conflicts), flush=True)
    return conflicts


def audit_media():
    import base64
    raw = os.environ["CLOUDINARY_URL"].strip().removeprefix("export ").strip().removeprefix("CLOUDINARY_URL=").strip().strip(chr(34)+chr(39))
    u = urllib.parse.urlsplit(raw)
    if not re.fullmatch("[a-zA-Z0-9_-]+", u.hostname or ""):
        raise ValueError("Invalid cloud name")
    credentials = urllib.parse.unquote(u.username) + ":" + urllib.parse.unquote(u.password)
    token = base64.b64encode(credentials.encode()).decode()
    params = {"prefix": "prompt-guide/", "max_results": 100}
    while True:
        url = "https://api.cloudinary.com/v1_1/" + u.hostname + "/resources/video/upload?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"Authorization": "Basic " + token})
        with urllib.request.urlopen(req, timeout=20) as response:
            page = json.load(response)
        for item in page["resources"]:
            pid = item["public_id"]
            match = re.fullmatch(r"prompt-guide/(\d{4}-\d{2}-\d{2}-\d{2})-([0-9a-f]{16})", pid)
            if not match:
                print("Media retained: unrecognized project video ID")
                continue
            path = Path(match[1] + ".mp4")
            ok = path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()[:16] == match[2]
            print("Media inventory", pid, "matches repository:", ok)
        if not page.get("next_cursor"):
            break
        params["next_cursor"] = page["next_cursor"]


def schedule():
    now = dt.datetime.now(TZ)
    orgs = query("{account{organizations{id ownerEmail}}}")["account"]["organizations"]
    org, = [o for o in orgs if (o.get("ownerEmail") or "").lower() == "webmasterilk100@gmail.com"]
    oid = json.dumps(org["id"])
    rows = query("{channels(input:{organizationId:"+oid+", filter:{isLocked:false}}){id service type isQueuePaused}}")["channels"]
    channels = {}
    for service in SERVICES:
        ch, = [r for r in rows if r["service"].lower()==service and not r["isQueuePaused"]]
        channels[service] = ch["id"]
    conflicts = audit_queue(now, oid, channels)
    try:
        audit_media()
    except Exception as exc:
        print("Media inspection unavailable:", type(exc).__name__)
    failures=[]
    for path in sorted(Path(".").glob("????-??-??-??.json")):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}-(19|21)",path.stem):
            continue
        due = dt.datetime.strptime(path.stem,"%Y-%m-%d-%H").replace(tzinfo=TZ)
        if not now < due < now+dt.timedelta(days=2):
            continue
        stamp=due.astimezone(dt.timezone.utc).isoformat().replace("+00:00","Z")
        data=json.loads(path.read_text())
        caption=data["title"]+"\n\n"+data["intro"]+"\n\n"+data["prompt"]
        posts=query("{posts(first:100,input:{organizationId:"+oid+",filter:{dueAt:{start:"+json.dumps(stamp)+",end:"+json.dumps(stamp)+"}}}){edges{node{id text status dueAt channelId}}}}")["posts"]["edges"]
        url=None
        for service, cid in channels.items():
            try:
                if (due.date(), service) in conflicts:
                    raise ValueError("Legacy slot already occupied for this channel and day")
                existing=[e["node"] for e in posts if e["node"]["channelId"]==cid and e["node"]["dueAt"] and dt.datetime.fromisoformat(e["node"]["dueAt"].replace("Z","+00:00"))==due]
                if existing:
                    if len(existing)!=1 or existing[0]["text"]!=caption or existing[0]["status"] not in ("scheduled","sent"):
                        raise ValueError("Slot occupied or unavailable")
                    print(path.stem,service,"already",existing[0]["status"])
                    continue
                if url is None:
                    url=upload(path.with_suffix(".mp4"))
                meta={"instagram":{"type":"reel","shouldShareToFeed":True,"isAiGenerated":True},"tiktok":{"isAiGenerated":True},"youtube":{"title":data["title"],"categoryId":"26","isAiGenerated":True}}
                post={"channelId":cid,"text":caption,"assets":[{"video":{"url":url}}],"schedulingType":"automatic","mode":"customScheduled","dueAt":stamp,"metadata":{service:meta[service]}}
                result=query("mutation($input:CreatePostInput!){createPost(input:$input){... on PostActionSuccess{post{id status dueAt}} ... on MutationError{message}}}",{"input":post})["createPost"]
                if "post" not in result: raise RuntimeError(result.get("message","Buffer rejected post"))
                saved=result["post"]
                if saved["status"]!="scheduled" or dt.datetime.fromisoformat(saved["dueAt"].replace("Z","+00:00"))!=due:
                    raise RuntimeError("Unexpected schedule: "+str(saved))
                print(path.stem,service,saved,flush=True)
            except Exception as exc:
                print(path.stem,service,str(exc),file=sys.stderr,flush=True)
                failures.append(service)
    if failures:
        raise SystemExit("Scheduling incomplete: "+", ".join(failures))

if __name__=="__main__":
    schedule()
