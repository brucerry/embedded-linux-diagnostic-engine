'use strict';
const a=require('node:assert/strict'), fs=require('node:fs'), crypto=require('node:crypto');
const {execFileSync}=require('node:child_process');
const {parseSymbols,close}=require('./parser.cjs');
const {versions}=require('./elf-dynamic-versions.cjs');
const pins={
  engine:'99a7d4d868b7067f3c43d7f634edca030e959e27e8d0f84bd079652b51589e6c',
  'libc.so':'78bcf23d0664375102655ae42cd2ba904a57a06eab7576c76cf17ff5263d71ed',
  'libgcc_s.so.1':'0b8db842a9938517087647a7a8448a232968e3b82bf54f50eccef23176df8219'
};
const readelf=(file,...flags)=>execFileSync('/usr/bin/readelf',['-W',...flags,'--',file],{
  encoding:'utf8',timeout:8000,maxBuffer:2*1024*1024,env:{LC_ALL:'C',PATH:'/usr/bin:/bin'}
});
const names=s=>s.match(/^[A-Za-z0-9_.+-]{1,160}$/)!==null;
function parseDynamic(text) {
  const found={}, needed=[];
  a.match(text,/Dynamic section at offset .* contains \d+ entries:/);
  for(const line of text.split('\n')){
    const t=line.match(/\((NEEDED|SONAME|RPATH|RUNPATH|FILTER|AUXILIARY|AUDIT|DEPAUDIT|TEXTREL)\)/)?.[1];
    if(!t)continue;
    a.ok(t==='NEEDED'||t==='SONAME','unmodeled dynamic-loader tag');
    const match=line.match(/\[([^\]]+)\]\s*$/);
    a.ok(match&&names(match[1]),'invalid dynamic library name');
    if(t==='SONAME'){a.ok(!found.soname,'duplicate SONAME');found.soname=match[1];}
    else {a.ok(!needed.includes(match[1]),'duplicate NEEDED');needed.push(match[1]);}
  }
  return {soname:found.soname??null, needed:needed.sort()};
}
function stage(phase,fn){
  try{return fn();}catch(cause){const e=Error(phase,{cause});e.phase=phase;throw e;}
}
function admit(file, name, checksum, machine) {
  const image=stage('private-input',()=>{
    const st=fs.lstatSync(file);
    a.ok(st.isFile()&&!st.isSymbolicLink()&&st.size>52&&st.size<=16*1024*1024);
    return fs.readFileSync(file);
  });
  stage('exact-bytes',()=>a.equal(crypto.createHash('sha256').update(image).digest('hex'),checksum));
  stage('elf-identity',()=>{
    a.equal(image.subarray(0,7).toString('hex'),'7f454c46020101');
    a.equal(image.readUInt16LE(18),machine);
    a.ok([2,3].includes(image.readUInt16LE(16)));
  });
  const dynamic=stage('dynamic-tags',()=>{
    const d=parseDynamic(readelf(file,'--dynamic'));
    if(name!=='engine')a.ok(d.soname===name||(name==='libc.so'&&d.soname===null));
    return d;
  });
  const soname=dynamic.soname??name;
  const needed=dynamic.needed;
  const interp=stage('program-headers',()=>[...readelf(file,'--program-headers').matchAll(/Requesting program interpreter: ([^\]\n]+)\]/g)].map(m=>m[1]));
  const count=image.readUInt16LE(60);
  const readTable=()=>readelf(file,'--use-dynamic','--syms');
  const table=stage('dynamic-readelf',readTable);
  const symbols=stage('dynamic-symbols',()=>parseSymbols(table));
  const ver=stage('version-tables',()=>versions(image));
  stage('version-dependencies',()=>{
    a.ok(ver.base===null||ver.base===soname);
    a.ok(Object.values(ver.needs).every(x=>needed.includes(x.soname)));
  });
  return {symbols,ver,needed,interp,soname,sectionHeaderCount:count};
}
function assess(main, providers) {
  const expected = Object.keys(providers).sort();
  stage('direct-dependencies',()=>a.deepEqual(main.needed,expected));
  const syms=Object.fromEntries(expected.map(k=>[k,providers[k].symbols]));
  const defs=Object.fromEntries(expected.map(k=>[k,providers[k].ver.defs]));
  stage('transitive-dependencies',()=>{for(const p of Object.values(providers))a.ok(p.needed.every(n=>Object.hasOwn(providers,n)&&n!==p.soname));});
  const reports=Object.fromEntries([['engine',main],...Object.entries(providers)].map(([name,o])=>[name,stage('resolve-'+name,()=>close(o.symbols,syms,o.ver.needs,defs))]));
  for(const r of Object.values(reports)){
    stage('missing-strong',()=>a.equal(r.strongMissing.length,0));
    stage('ambiguous-resolution',()=>a.equal(r.ambiguous.length,0));
  }
  return reports;
}
if(require.main===module){
  a.equal(process.argv.length,5);
  const [app,libc,libgcc]=process.argv.slice(2);
  const names=['engine','libc.so','libgcc_s.so.1'];
  const objects={}, outcome=[];
  for(const [i,name] of names.entries()){
    const file=[app,libc,libgcc][i];
    try{
      objects[name]=admit(file,name,pins[name],183);
      if(name==='engine')stage('loader',()=>a.deepEqual(objects[name].interp,['/lib/ld-musl-aarch64.so.1']));
      outcome.push({object:name,ok:true,sectionHeaderCount:objects[name].sectionHeaderCount});
    }catch(e){
      const row={object:name,ok:false,phase:e.phase??'unexpected'};
      if(objects[name]?.sectionHeaderCount!==undefined)row.sectionHeaderCount=objects[name].sectionHeaderCount;
      if(e.phase==='dynamic-symbols'&&/^(oversize|missing table|header|count|symbol row|null symbol|symbol metadata)$/.test(e.cause?.message??''))row.reason=e.cause.message;
      if(e.phase==='exact-bytes'&&/^[0-9a-f]{64}$/.test(e.cause?.actual??''))row.observed=e.cause.actual;
      outcome.push(row);
    }
  }
  if(outcome.some(x=>!x.ok)){
    console.log('::error title=Filogic ELF input diagnosis::'+JSON.stringify(outcome));
    process.exit(1);
  }
  let reports;
  try{reports=assess(objects.engine,{'libc.so':objects['libc.so'],'libgcc_s.so.1':objects['libgcc_s.so.1']});}
  catch(e){
    console.log('::error title=Filogic static resolution diagnosis::'+JSON.stringify({phase:e.phase??'unexpected'}));
    process.exit(1);
  }
  console.log(JSON.stringify({staticClosure:true,compiledFor:'aarch64',inputs:pins,sectionHeaderCounts:Object.fromEntries(outcome.map(x=>[x.object,x.sectionHeaderCount])),counts:Object.fromEntries(Object.entries(reports).map(([n,r])=>[n,{strong:r.strong,weakUnresolved:r.weakMissing.length}])),runtimeVerified:false,installationVerified:false,physicalQualified:false}));
}
module.exports={admit,parseDynamic,assess};
