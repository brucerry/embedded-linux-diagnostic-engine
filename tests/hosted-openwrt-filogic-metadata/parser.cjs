function parseSymbols(input){
  if(input.length>2_000_000)throw Error("oversize");
  const lines=input.trim().split(/\r?\n/);
  if(lines.length<3)throw Error("missing table");
  const header=lines.shift().match(/^Symbol table (?:'\.dynsym'|for image) contains (\d+) entr(?:y|ies):$/);
  if(!header||!/^ *Num: +Value +Size +Type +Bind +Vis +Ndx +Name *$/.test(lines.shift()))throw Error("header");
  if(lines.length!==Number(header[1]))throw Error("count");
  return lines.flatMap((line,i)=>{
    const m=line.match(/^\s*(\d+):\s+[0-9a-fA-F]+\s+(?:\d+|0x[0-9a-fA-F]+)\s+([A-Z_]+)\s+([A-Z_]+)\s+(DEFAULT|PROTECTED|HIDDEN|INTERNAL)\s+(UND|ABS|COM|\d+)(?:\s+(\S+)(?:\s+\((\d+)\))?)?\s*$/);
    if(!m||Number(m[1])!==i)throw Error("symbol row");
    const [_,n,type,bind,vis,ndx,name,ix]=m;
    if(i===0){if(name||ndx!=="UND"||bind!=="LOCAL")throw Error("null symbol");return [];}
    if(!name&&type==='SECTION'&&bind==='LOCAL'&&vis==='DEFAULT'&&/^\d+$/.test(ndx)&&!ix)return [];
    const nm=name?.match(/^([^@]+)(?:(@@?)([^@]+))?$/);
    if(!nm||!["LOCAL","GLOBAL","WEAK","UNIQUE"].includes(bind)||((ndx==="UND")&&(nm[2]==="@@"||Boolean(nm[3])!==Boolean(ix)))||(ndx!=="UND"&&ix))throw Error("symbol metadata");
    return [{type,bind,vis,ndx,base:nm[1],version:nm[3]??null,default:nm[2]==="@@",versionIndex:ix?Number(ix):null}];
  });
}

function close(imports,libs,needs,defs){
  const sonames=Object.keys(libs);
  if(!sonames.length||sonames.some(x=>!defs[x]))throw Error("provider identity missing");
  const visible=s=>s.ndx!=="UND"&&s.ndx!=="COM"&&["GLOBAL","WEAK","UNIQUE"].includes(s.bind)&&["DEFAULT","PROTECTED"].includes(s.vis);
  const report={strong:0,weakMissing:[],strongMissing:[],ambiguous:[]};
  for(const r of imports.filter(s=>s.ndx==="UND")){
    if(!["GLOBAL","WEAK"].includes(r.bind)||r.vis!=="DEFAULT")throw Error("import metadata");
    if(r.bind==="GLOBAL")report.strong++;
    const owner=r.version?needs[r.versionIndex]:null;
    if(r.version&&(!owner||owner.version!==r.version||!sonames.includes(owner.soname)))throw Error("unknown version or provider");
    const hit=[];
    for(const file of owner?[owner.soname]:sonames)for(const s of libs[file]){
      if(!visible(s)||s.base!==r.base||!(r.type==="NOTYPE"||s.type===r.type||(r.type==="FUNC"&&s.type==="IFUNC")))continue;
      if(r.version?(s.version!==r.version||!defs[file].includes(s.version)):(s.version&&!s.default))continue;
      hit.push(file);
    }
    if(!hit.length)report[r.bind==="WEAK"?"weakMissing":"strongMissing"].push(r.base);
    if(hit.length>1)report.ambiguous.push(r.base);
  }
  return report;
}

function parseVersions(input){
  if(input.length>2_000_000)throw Error("version output too large");
  if(input.trim()==="No version information found in this file.")return {needs:Object.create(null),defs:[],base:null};
  const blocks=input.trim().split(/\r?\n\s*\r?\n/);
  const needs=Object.create(null), defs=[], ids=new Set(), suppliers=new Set(), types=new Set();
  let base=null;
  const bounded=s=>{const n=Number(s);if(!Number.isInteger(n)||n<1||n>32767)throw Error("version bounds");return n;};
  for(const block of blocks){
    const lines=block.split(/\r?\n/);
    const h=lines.shift().match(/^Version (symbols|needs|definition) section '\.gnu\.(version(?:_[rd])?)' contains (\d+) entr(?:y|ies):$/);
    if(!h||types.has(h[1])||h[2]!=={symbols:"version",needs:"version_r",definition:"version_d"}[h[1]])throw Error("section header");
    types.add(h[1]);const expected=bounded(h[3]);
    const link=lines.shift().match(/^\s*Addr: 0x[0-9a-f]+\s+Offset: 0x[0-9a-f]+\s+Link: \d+ \((\.dynsym|\.dynstr)\)$/i);
    if(!link||link[1]!== (h[1]==="symbols"?".dynsym":".dynstr"))throw Error("section link");
    if(h[1]==="symbols")continue;
    let n=0, left=0, provider=null, parent=0;
    for(const line of lines){
      if(h[1]==="needs"){
        const p=line.match(/^\s*(?:0x)?[0-9a-f]+:\s+Version: 1\s+File: ([A-Za-z0-9_.+-]+)\s+Cnt: (\d+)\s*$/i);
        if(p){
          if(left!==0||suppliers.has(p[1]))throw Error("need provider changed or repeated");
          n++;provider=p[1];suppliers.add(provider);left=bounded(p[2]);continue;
        }
        const m=line.match(/^\s*(?:0x)?[0-9a-f]+:\s+Name: ([A-Za-z0-9_.+-]+)\s+Flags: (none|WEAK)\s+Version: (\d+)\s*$/i);
        if(!m||left<1)throw Error("need record");
        const index=bounded(m[3]);
        if(index<2||Object.hasOwn(needs,index))throw Error("duplicate or reserved index");
        needs[index]={soname:provider,version:m[1]};left--;
      }else{
        const m=line.match(/^\s*(?:0x)?[0-9a-f]+:\s+Rev: 1\s+Flags: (none|BASE|WEAK|BASE \| WEAK)\s+Index: (\d+)\s+Cnt: (\d+)\s+Name: ([A-Za-z0-9_.+-]+)\s*$/i);
        if(m){
          if(left!==0)throw Error("missing parent");
          const idx=bounded(m[2]); if(ids.has(idx))throw Error("duplicate definition");
          n++; ids.add(idx); left=bounded(m[3])-1;parent=0;
          if(m[1].includes("BASE")){if(base!==null||idx!==1||left)throw Error("base");base=m[4];}
          else{if(idx<2||defs.includes(m[4]))throw Error("invalid definition");defs.push(m[4]);}
          continue;
        }
        const p=line.match(/^\s*(?:0x)?[0-9a-f]+:\s+Parent (\d+): ([A-Za-z0-9_.+-]+)\s*$/i);
        if(!p||left<1||Number(p[1])!==++parent||!defs.includes(p[2]))throw Error("unexpected parent");
        left--;
      }
    }
    if(n!==expected||left!==0||(h[1]==="definition"&&base===null))throw Error("incomplete table");
  }
  if(!types.has("symbols"))throw Error("missing version symbols");
  for(const index of Object.keys(needs))if(ids.has(Number(index)))throw Error("overlapping version indexes");
  return {needs,defs,base};
}
module.exports={parseSymbols,close,parseVersions};
