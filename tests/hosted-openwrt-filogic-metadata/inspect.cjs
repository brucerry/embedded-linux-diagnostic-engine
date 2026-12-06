'use strict';
const a=require('node:assert/strict'), fs=require('node:fs'), crypto=require('node:crypto');
const {execFileSync}=require('node:child_process');
const {parseSymbols,parseVersions,close}=require('./parser.cjs');
const pins={
  engine:'99a7d4d868b7067f3c43d7f634edca030e959e27e8d0f84bd079652b51589e6c',
  'libc.so':'78bcf23d0664375102655ae42cd2ba904a57a06eab7576c76cf17ff5263d71ed',
  'libgcc_s.so.1':'0b8db842a9938517087647a7a8448a232968e3b82bf54f50eccef23176df8219'
};
const readelf=(file,flag)=>execFileSync('/usr/bin/readelf',['-W',flag,'--',file],{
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
function admit(file, name, checksum, machine) {
  const st=fs.lstatSync(file);
  a.ok(st.isFile()&&!st.isSymbolicLink()&&st.size>52&&st.size<=16*1024*1024);
  const image=fs.readFileSync(file);
  a.equal(crypto.createHash('sha256').update(image).digest('hex'),checksum,'input digest mismatch');
  a.equal(image.subarray(0,7).toString('hex'),'7f454c46020101','not little-endian ELF64');
  a.equal(image.readUInt16LE(18),machine,'unexpected ELF machine');
  a.ok([2,3].includes(image.readUInt16LE(16)),'not executable or shared object');
  const dynamic=parseDynamic(readelf(file,'--dynamic'));
  if(name!=='engine')a.ok(dynamic.soname===name||(name==='libc.so'&&dynamic.soname===null),'refused SONAME');
  const soname=dynamic.soname??name;
  const needed=dynamic.needed;
  const interp=[...readelf(file,'--program-headers').matchAll(/Requesting program interpreter: ([^\]\n]+)\]/g)].map(m=>m[1]);
  const symbols=parseSymbols(readelf(file,'--dyn-syms')), ver=parseVersions(readelf(file,'--version-info'));
  a.ok(ver.base===null||ver.base===soname,'wrong version base');
  a.ok(Object.values(ver.needs).every(x=>needed.includes(x.soname)),'version need not in declared dependencies');
  return {symbols,ver,needed,interp,soname};
}
function assess(main, providers) {
  const expected = Object.keys(providers).sort();
  a.deepEqual(main.needed,expected);
  const syms=Object.fromEntries(expected.map(k=>[k,providers[k].symbols]));
  const defs=Object.fromEntries(expected.map(k=>[k,providers[k].ver.defs]));
  for(const p of Object.values(providers))a.ok(p.needed.every(n=>Object.hasOwn(providers,n)&&n!==p.soname),'unexpected transitive dependency');
  const reports=Object.fromEntries([['engine',main],...Object.entries(providers)].map(([name,o])=>[name,close(o.symbols,syms,o.ver.needs,defs)]));
  for(const r of Object.values(reports)){
    a.equal(r.strongMissing.length,0,'strong imports missing');
    a.equal(r.ambiguous.length,0,'ambiguous symbol resolution');
  }
  return reports;
}
if(require.main===module){
  a.equal(process.argv.length,5);
  const [app,libc,libgcc]=process.argv.slice(2);
  const e=admit(app,'engine',pins.engine,183);
  a.deepEqual(e.interp,['/lib/ld-musl-aarch64.so.1']);
  const libs={'libc.so':admit(libc,'libc.so',pins['libc.so'],183),'libgcc_s.so.1':admit(libgcc,'libgcc_s.so.1',pins['libgcc_s.so.1'],183)};
  const reports=assess(e,libs);
  console.log(JSON.stringify({staticClosure:true,compiledFor:'aarch64',inputs:pins,counts:Object.fromEntries(Object.entries(reports).map(([n,r])=>[n,{strong:r.strong,weakUnresolved:r.weakMissing.length}])),runtimeVerified:false,installationVerified:false,physicalQualified:false}));
}
module.exports={admit,parseDynamic,assess};
