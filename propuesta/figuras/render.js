const {chromium}=require('playwright-core'),path=require('path'),os=require('os');
(async()=>{const b=await chromium.launch({executablePath:process.env.CHROME});
const p=await b.newPage({deviceScaleFactor:4,viewport:{width:800,height:600}});
for(const f of ['a_arquitectura','b_evolucion','c_fresado','d_app']){
 await p.goto('file://'+path.join(__dirname,f+'.html'));await p.evaluate(()=>document.fonts.ready);
 const e=await p.$('#fig');await e.screenshot({path:path.join(__dirname,f+'.png')});
 console.log(f,JSON.stringify(await e.boundingBox()));}
await b.close()})()
