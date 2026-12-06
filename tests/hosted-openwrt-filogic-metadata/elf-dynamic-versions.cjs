'use strict';
const a=require('node:assert/strict');
const bounded=(n,max,name)=>{a.ok(Number.isSafeInteger(n)&&n>=0&&n<=max,name);return n;};
function versions(buf){
    a.ok(Buffer.isBuffer(buf)&&buf.length>=64&&buf.length<=16*1024*1024);
    const limit=buf.length;
    a.equal(buf.slice(0,7).toString('hex'),'7f454c46020101');
    const safe=x=>bounded(Number(x),Number.MAX_SAFE_INTEGER,'ELF64 field');
    const off=safe(buf.readBigUInt64LE(32)), size=buf.readUInt16LE(54), n=buf.readUInt16LE(56);
    a.equal(size,56);
    a.ok(off>=64&&n>0&&n<=128&&off+size*n<=limit);
    const loads=[],dyn=[];
    for(let j=0;j<n;j++){
        const p=off+j*size, t=buf.readUInt32LE(p);
        if(t!==1&&t!==2)continue;
        const offset=safe(buf.readBigUInt64LE(p+8)), va=safe(buf.readBigUInt64LE(p+16)), length=safe(buf.readBigUInt64LE(p+32)), mem=safe(buf.readBigUInt64LE(p+40));
        a.ok(offset+length<=limit&&length<=mem&&Number.isSafeInteger(va+length));
        (t===1?loads:dyn).push({offset,va,length});
    }
    a.equal(dyn.length,1);
    const map=(va,len)=>{
        a.ok(len>0&&len<=limit&&Number.isSafeInteger(va+len));
        const valid=loads.filter(x=>va>=x.va&&va+len<=x.va+x.length);
        a.equal(valid.length,1,'virtual mapping missing or ambiguous');
        return valid[0].offset+va-valid[0].va;
    };
    const d=dyn[0];a.equal(d.length%16,0);
    a.ok(d.length>=16&&d.length<=65536&&map(d.va,d.length)===d.offset);
    const tags=new Map(), wanted=new Set([5,10,0x6ffffff0,0x6ffffffc,0x6ffffffd,0x6ffffffe,0x6fffffff]);
    let ended=false;
    for(let i=0;i<d.length;i+=16){
        const p=d.offset+i, tag=buf.readBigUInt64LE(p);
        if(tag===0n){ended=true;break;}
        if(tag>BigInt(Number.MAX_SAFE_INTEGER)||!wanted.has(Number(tag)))continue;
        const k=Number(tag);a.ok(!tags.has(k),'duplicate dynamic tag');
        tags.set(k,safe(buf.readBigUInt64LE(p+8)));
    }
    a.ok(ended&&tags.has(5)&&tags.has(10));
    const strSize=bounded(tags.get(10),1024*1024,'dynamic string size');
    const str=map(tags.get(5),strSize);
    const name=(offset)=>{
        a.ok(offset>0&&offset<strSize);
        const start=str+offset,end=buf.indexOf(0,start);
        a.ok(end>start&&end<str+strSize&&end-start<=160);
        const value=buf.toString('ascii',start,end);
        a.match(value,/^[A-Za-z0-9_.+-]+$/);
        for(let i=start;i<end;i++)a.ok(buf[i]<128);
        return value;
    };
    const take=(p,sz)=>map(p,sz);
    const step=(p,n,min,last)=>{
        if(last){a.equal(n,0);return p;}
        a.ok(n>=min&&n%4===0&&n<=limit);
        return p+n;
    };
    const link=(p,n,min)=>{a.ok(n>=min&&n%4===0&&n<=limit);return p+n;};
    const table=(begin,cnt)=>{
        a.equal(tags.has(begin),tags.has(cnt),'incomplete version table');
        if(!tags.has(begin))return [0,0];
        const count=bounded(tags.get(cnt),1024,'version-record count');
        a.ok(count>0&&tags.has(0x6ffffff0));return [tags.get(begin),count];
    };
    const defs=[],ids=new Map(),needs=Object.create(null);
    let base=null;
    let [cursor,count]=table(0x6ffffffc,0x6ffffffd);
    for(let i=0;i<count;i++){
        const p=take(cursor,20);
        a.equal(buf.readUInt16LE(p),1);
        const flags=buf.readUInt16LE(p+2),idx=buf.readUInt16LE(p+4),n=bounded(buf.readUInt16LE(p+6),128,'definition aux count');
        a.ok(flags<=3&&idx>0&&idx<0x8000&&n>0&&!ids.has(idx));
        let aux=link(cursor,buf.readUInt32LE(p+12),20);
        for(let j=0;j<n;j++){
            const k=take(aux,8),label=name(buf.readUInt32LE(k));
            if(j===0){
                a.ok(![...ids.values()].includes(label));ids.set(idx,label);
                if(flags&1){a.ok(base===null&&n===1&&idx===1);base=label;}
                else {a.ok(idx>=2);defs.push(label);}
            }else a.ok(defs.slice(0,-1).includes(label),'invalid definition parent');
            aux=step(aux,buf.readUInt32LE(k+4),8,j===n-1);
        }
        cursor=step(cursor,buf.readUInt32LE(p+16),20,i===count-1);
    }
    if(count)a.ok(base);
    [cursor,count]=table(0x6ffffffe,0x6fffffff);
    const files=new Set();
    for(let i=0;i<count;i++){
        const p=take(cursor,16);
        a.equal(buf.readUInt16LE(p),1);
        const n=bounded(buf.readUInt16LE(p+2),128,'need aux count'),soname=name(buf.readUInt32LE(p+4));
        a.ok(n>0&&!files.has(soname));files.add(soname);
        let aux=link(cursor,buf.readUInt32LE(p+8),16);
        for(let j=0;j<n;j++){
            const k=take(aux,16),flags=buf.readUInt16LE(k+4),idx=buf.readUInt16LE(k+6),version=name(buf.readUInt32LE(k+8));
            a.ok((flags===0||flags===2)&&idx>=2&&idx<0x8000&&!Object.hasOwn(needs,idx)&&!ids.has(idx));
            needs[idx]={soname,version};
            aux=step(aux,buf.readUInt32LE(k+12),16,j===n-1);
        }
        cursor=step(cursor,buf.readUInt32LE(p+12),16,i===count-1);
    }
    return {base,defs,needs};
}
module.exports={versions};
