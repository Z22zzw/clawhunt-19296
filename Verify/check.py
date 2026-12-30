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
def totals_by_sku(rows):
 totals={}
 available={}
 keys=set()
 for x in rows:
  key=(x['shop'],x['sku'])
  assert key not in keys, ('duplicate shelf',key)
  keys.add(key)
  sku=x['sku']
  assert x['stock']>=0 and x['inbound']>=0 and x['available']>=0
  assert sku not in available or available[sku]==x['available'], ('shared warehouse mismatch',sku)
  available[sku]=x['available']
  totals[sku]=totals.get(sku,0)+x['stock']+x['inbound']
 return {sku:qty+available[sku] for sku,qty in totals.items()}
def state():
 return req('/data'),req('/ledger')
def ledger_expected(items):
 return [dict(ticket=ticket,shop=shop,sku=sku,units=units,stage=stage) for ticket,shop,sku,units,stage in items]
def ledger_matches(actual,expected):
 return isinstance(actual,list) and [{k:x.get(k) for k in e} for x,e in zip(actual,expected)]==expected and len(actual)==len(expected)
ok('门店补货' in html and '中心仓' in html,'dashboard')
ok(len(req('/data?shop=EAST'))==3 and len(req('/data?sku=R10'))==2,'store and SKU filters')
for x in baseline:
 d=max(0,x['daily']*x['days']+x['reserve']-x['stock']-x['inbound'])
 k=x['pack'];ok(x['demand']==d and x['suggest']==k*min((d+k-1)//k,x['available']//k),x['shop']+' '+x['sku']+' demand and pack cap')
ok(req('/ledger')==[],'no moves at startup')
for i in [0,1,-12,72,12.5,'+12','5e2',True,False,'0012']:ship('EAST','R10',i,'TEST',code=422)
for bad_ticket in ['T!','abc1','ABC','X'*31]:ship('EAST','R10',12,bad_ticket,code=422)
ship('EAST','M30',8,'SHORT',code=422)
ship('EAST','R10',12,'STALE',ver=4,code=409)
ship('NONE','R10',12,'MISSING',code=404)
receive('UNKNOWN',404)
ok(req('/data')==baseline and not req('/ledger'),'invalid or stale submissions cannot change inventory')
import secrets
ref=secrets.token_hex(5).upper()
part='P-'+secrets.token_hex(5).upper()
ok(ship('EAST','R10',60,ref)['inbound']==60,'round up shortage 50 to five cartons')
east=row('EAST','R10');west=row('WEST','R10')
ok((east['stock'],east['inbound'],east['available'])==(11,60,24),'first dispatch debits warehouse and credits inbound only')
old_east=next(r for r in baseline if r['shop']=='EAST' and r['sku']=='R10')['lock_version']
ok(east['lock_version']>old_east,'successful dispatch advances shelf version')
ok(west['suggest']==24 and west['stock']==5 and west['inbound']==0 and west['available']==24,'shared warehouse now has two cartons')
after_first=state()
ok(ledger_matches(after_first[1],ledger_expected([(ref,'EAST','R10',60,'moving')])), 'dispatch ledger identity and quantity')
ship('EAST','R10',12,'OLD-'+secrets.token_hex(5).upper(),ver=old_east,code=409)
ship('WEST','R10',12,ref,code=409)
ship('WEST','R10',36,'EXCESS',code=422)
ok(state()==after_first,'duplicate and excessive dispatch are atomic')
ship('WEST','R10',12,part)
ok(row('EAST','R10')['available']==12 and row('WEST','R10')['inbound']==12,'partial dispatch')
received=receive(ref)
ok(ledger_matches([received],ledger_expected([(ref,'EAST','R10',60,'received')])),'receipt identifies the exact transfer')
after_receipt=state()
receive(ref,409)
ok(state()==after_receipt,'replayed receipt is atomic')
x=row('EAST','R10');w=row('WEST','R10')
ok(x['stock']==71 and x['inbound']==0 and x['suggest']==0 and x['available']==12,'receipt balances and no double count')
ok((w['stock'],w['inbound'],w['available'])==(5,12,12),'receipt cannot modify another shelf')
ok(x['lock_version']>east['lock_version'],'receipt advances shelf version')
current=req('/data')
ok(totals_by_sku(current)==totals_by_sku(baseline),'per-SKU inventory conservation')
expected=ledger_expected([(ref,'EAST','R10',60,'received'),(part,'WEST','R10',12,'moving')])
ok(ledger_matches(req('/ledger'),expected),'ledger creation order, ticket, shop, SKU, quantity and transitions')
untouched=[r for r in baseline if r['sku']!='R10']
ok([r for r in current if r['sku']!='R10']==untouched,'unrelated SKU rows unchanged, including historical inbound')
ok('已入库' in page() and ref in page(),'receipt reflected on dashboard')
print(count,'checks passed')