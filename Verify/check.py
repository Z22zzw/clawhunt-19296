import json, re, sys, time, urllib.error, urllib.request, http.cookiejar, os
base='http://127.0.0.1:'+str(int(sys.argv[1]))
client=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
count=0
def ok(cond,title):
 global count
 if not cond:raise AssertionError(title)
 count+=1;print("PASS",title)
def page():
 global token
 html=client.open(base+'/',timeout=55).read().decode()
 token=re.search(r'name="csrf-token" content="([^"]+)"',html).group(1)
 return html
def req(path,data=None,status=200,csrf=True):
 h={'Accept':'application/json','Content-Type':'application/json'}
 if csrf:h['X-CSRF-Token']=token
 request=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers=h)
 try:r=client.open(request,timeout=35)
 except urllib.error.HTTPError as ex:r=ex
 body=r.read().decode()
 if r.status!=status:raise AssertionError((path,r.status,status,body[:120]))
 return json.loads(body) if body.startswith(('{','[')) else body
html=page()
baseline=req('/data')
ok(len(baseline)>=4,"seed read")
start=time.monotonic()
for i in range(8):req('/data')
ok(time.monotonic()-start<8,"eight local reads below 8 s")
if '--baseline' in sys.argv:print("baseline read OK");sys.exit()
def row(shop,sku):
 data=req('/data?shop='+shop+'&sku='+sku)
 assert len(data)==1
 return data[0]
def ship(shop,sku,qty,ref,ver=0,code=200):
 return req('/shops/'+shop+'/'+sku+'/dispatch',dict(units=qty,ticket=ref,version=ver),code)
def receive(ref,code=200):return req('/transfers/'+ref+'/receive',{},code)
def total(rows):
 return sum(x['stock']+x['inbound'] for x in rows)+sum({x['sku']:x['available'] for x in rows}.values())
ok('门店补货' in html and '中心仓' in html,'dashboard')
ok(len(req('/data?shop=EAST'))==3 and len(req('/data?sku=R10'))==2,'store and SKU filters')
for x in baseline:
 d=max(0,x['daily']*x['days']+x['reserve']-x['stock']-x['inbound'])
 k=x['pack'];ok(x['demand']==d and x['suggest']==k*min((d+k-1)//k,x['available']//k),x['shop']+' '+x['sku']+' demand and pack cap')
ok(req('/ledger')==[],'no moves at startup')
for i in [0,1,-12,72,12.5,'+12','5e2']:ship('EAST','R10',i,'TEST',code=422)
ship('EAST','R10',12,'T!',code=422)
ship('EAST','M30',8,'SHORT',code=422)
ship('EAST','R10',12,'STALE',ver=4,code=409)
ship('NONE','R10',12,'MISSING',code=404)
receive('UNKNOWN',404)
ok(req('/data')==baseline and not req('/ledger'),'invalid or stale submissions cannot change inventory')
import secrets
ref=secrets.token_hex(5).upper()
ok(ship('EAST','R10',60,ref)['inbound']==60,'round up shortage 50 to five cartons')
ok(row('WEST','R10')['suggest']==24,'shared warehouse now has two cartons')
ship('WEST','R10',12,ref,code=409)
ship('WEST','R10',36,'EXCESS',code=422)
ship('WEST','R10',12,'PART-1')
ok(row('EAST','R10')['available']==12 and row('WEST','R10')['inbound']==12,'partial dispatch')
ok(receive(ref)['stage']=='received','receipt')
receive(ref,409)
x=row('EAST','R10');ok(x['stock']==71 and x['inbound']==0 and x['suggest']==0,'receipt balances and no double count')
ok(total(req('/data'))==total(baseline),'inventory conservation')
ok([m['stage'] for m in req('/ledger')]==['received','moving'],'ledger order and transitions')
ok('已入库' in page() and ref in page(),'receipt reflected on dashboard')
print(count,'checks passed')