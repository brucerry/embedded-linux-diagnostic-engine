import copy,json,os,re,sys
SOURCE='59b8bab7c037822168bd8480ed3ff4e1c2c089ac'
TREE='46390bf87dcc9bde921bfa8c63b735e77c593503'
NAMES={'eld-engine-linux-aarch64-musl','eld-engine-linux-x86_64-gnu'}
def check(ok,msg):
    if not ok: raise ValueError(msg)
def compare(a,b):
    for x in [a,b]:
        check(type(x) is dict and set(x)=={'source','tree','inputs','boot','rows'},'receipt shape')
        check(x['source']==SOURCE and x['tree']==TREE,'source mismatch')
        for k in ['inputs','boot']:
            check(type(x[k]) is str and re.fullmatch('[a-f0-9]{64}',x[k]),'invalid hex receipt')
        check(type(x['rows']) is dict and set(x['rows'])==NAMES,'binary set mismatch')
        for value in x['rows'].values():
            check(type(value) is list and len(value)==2 and type(value[0]) is str and re.fullmatch('[a-f0-9]{64}',value[0]) and
                  type(value[1]) is int and 0<value[1]<64*1024*1024,'invalid binary receipt')
    check(a['boot']!=b['boot'],'same boot witness')
    check(a['inputs']==b['inputs'],'build environment mismatch')
    check(a['rows']==b['rows'],'binary bytes mismatch')
    return dict(source=SOURCE,tree=TREE,inputs=a['inputs'],binaries=a['rows'],twoBoots=True,preflightOnly=True,publishAuthorized=False,boardQualified=False)
def self_test():
    a=dict(source=SOURCE,tree=TREE,inputs='a'*64,boot='b'*64,rows={k:['c'*64,500] for k in NAMES})
    b=copy.deepcopy(a);b['boot']='d'*64
    assert compare(a,b)['preflightOnly']
    for key,value in [('boot',a['boot']),('tree','0'*40),('inputs','0'*64),('rows',{}),('rows',{k:['f'*64,500] for k in NAMES})]:
        candidate=copy.deepcopy(b);candidate[key]=value
        try: compare(a,candidate)
        except ValueError: continue
        raise AssertionError("accepted invalid "+key)
if __name__=='__main__':
    if sys.argv[1:]==['--self-test']:
        self_test()
    else:
        try:
            x=compare(*(json.loads(os.environ[k]) for k in ['FIRST_RECEIPT','SECOND_RECEIPT']))
        except (KeyError,ValueError,TypeError) as e:
            raise SystemExit("Engine reproduction refused: "+str(e))
        print('::notice title=Engine two-host pinned preflight reproduction::'+json.dumps(x,sort_keys=True,separators=(',',':')))
