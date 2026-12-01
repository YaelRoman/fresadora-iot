const fs=require('fs'),path=require('path');
const D=require('docx');
const {Document,Packer,Paragraph,TextRun,Table,TableRow,TableCell,ImageRun,WidthType,BorderStyle,ShadingType,HeadingLevel,LevelFormat,AlignmentType,VerticalAlign,TableLayoutType}=D;
const W=10944, INK='17212B',MUT='5A6672',NAVY='1D3A5F',CU='B9651F',LINE='D5DBE1';
const FS=+process.env.FS||17;
const fig=path.join(__dirname,'figuras');
const size=(f)=>{const b=fs.readFileSync(path.join(fig,f));return [b.readUInt32BE(16)/4,b.readUInt32BE(20)/4]};
const none={style:BorderStyle.NONE,size:0,color:'FFFFFF'};
const noB={top:none,bottom:none,left:none,right:none};
const noT={...noB,insideHorizontal:none,insideVertical:none};
const thin={style:BorderStyle.SINGLE,size:4,color:LINE};
// **negrita** dentro del texto
const runs=(t,o={})=>t.split(/(\*\*[^*]+\*\*)/).filter(Boolean).map(s=>s.startsWith('**')?new TextRun({text:s.slice(2,-2),bold:true,...o}):new TextRun({text:s,...o}));
const P=(t,o={})=>new Paragraph({children:runs(t,o.run||{}),spacing:{before:o.before||0,after:o.after??30,line:o.line||228},alignment:o.align,keepLines:true});
const H=(t,before=60)=>new Paragraph({heading:HeadingLevel.HEADING_2,children:[new TextRun({text:t,font:'Calibri',size:21,bold:true,color:NAVY})],spacing:{before,after:16},keepNext:true});
const B=t=>new Paragraph({children:runs(t),numbering:{reference:'b',level:0},spacing:{after:10,line:228}});
const img=(f,alt)=>{const [w,h]=size(f);return new Paragraph({spacing:{before:10,after:20},children:[new ImageRun({type:'png',data:fs.readFileSync(path.join(fig,f)),transformation:{width:w,height:h},altText:{title:alt,description:alt,name:f}})]})};
const lc=(w,children,extra={})=>new TableCell({width:{size:w,type:WidthType.DXA},borders:noB,margins:{top:0,bottom:0,left:extra.l??0,right:extra.r??0},verticalAlign:VerticalAlign.TOP,children});
const layout=(ws,cells)=>new Table({width:{size:ws.reduce((a,b)=>a+b),type:WidthType.DXA},columnWidths:ws,layout:TableLayoutType.FIXED,borders:noT,rows:[new TableRow({children:cells})]});
function grid(ws,rows,opt={}){const hl=opt.highlight;return new Table({width:{size:ws.reduce((a,b)=>a+b),type:WidthType.DXA},columnWidths:ws,layout:TableLayoutType.FIXED,
 borders:{top:thin,bottom:thin,left:none,right:none,insideHorizontal:thin,insideVertical:none},
 rows:rows.map((r,i)=>new TableRow({tableHeader:i===0,cantSplit:true,children:r.map((c,j)=>new TableCell({width:{size:ws[j],type:WidthType.DXA},margins:{top:12,bottom:12,left:50,right:50},
  shading:i===0?{type:ShadingType.CLEAR,fill:NAVY,color:'auto'}:(i===hl?{type:ShadingType.CLEAR,fill:'FBEEE2',color:'auto'}:undefined),
  children:[new Paragraph({spacing:{after:0,line:204},children:runs(c,{size:FS-1,...(i===0?{color:'FFFFFF',bold:true}:{})})})]}))}))})}


function cmp(){
 const ws=[1644,1860,1860,1860,1860,1860], HL='FBEEE2', G='1F7A55', X='9AA3AC';
 const P_=[
  ['c_proy.jpg','SRM-20 + este proyecto','≈ US$200','sobre una SRM-20 existente'],
  ['c_srm.jpg','Roland SRM-20 sola','US$4,895','distribuidor'],
  ['c_bantam.jpg','Bantam Desktop CNC','US$6,999','precio de lista'],
  ['c_lpkf.jpg','LPKF ProtoMat E44','Cotización','usada: ≈ US$6,500'],
  ['c_carvera.jpg','Makera Carvera Air','US$1,999','oferta; lista US$2,699'],
 ];
 const R_=[
  ['Área de trabajo (mm)','203 × 152 × 60','203 × 152 × 60','178 × 229 × 83','229 × 305 × 5','300 × 200 × 130'],
  ['Husillo máximo','7,000 rpm','7,000 rpm','28,000 rpm','40,000 rpm','13,000 rpm'],
  ['Conexión','Wi-Fi','USB','USB','USB','Wi-Fi y USB'],
  ['Control desde celular','y','n','—','—','y'],
  ['Trabajos en la máquina','y','n','—','—','y'],
  ['Medición de altura','Sonda','Manual','Sonda','Micrómetro','Automática'],
  ['Flujo directo a PCB','KiCad','n','Gerber','CircuitPro','—'],
  ['Historial y datos abiertos','y','n','—','—','—'],
 ];
 const cell=(w,kids,j,o={})=>new TableCell({width:{size:w,type:WidthType.DXA},verticalAlign:VerticalAlign.CENTER,margins:{top:o.t??8,bottom:o.b??8,left:30,right:30},shading:j===1?{type:ShadingType.CLEAR,fill:HL,color:'auto'}:undefined,children:kids});
 const para=(ch,al=AlignmentType.CENTER)=>new Paragraph({alignment:al,spacing:{after:0,line:190},children:ch});
 const v=x=>x==='y'?new TextRun({text:'✓',font:'Segoe UI Symbol',bold:true,size:17,color:G}):x==='n'?new TextRun({text:'✕',font:'Segoe UI Symbol',size:15,color:X}):new TextRun({text:x,size:15,color:x==='—'?X:INK});
 const pic=f=>new ImageRun({type:'jpg',data:fs.readFileSync(path.join(fig,'img',f)),transformation:{width:87,height:53},altText:{title:f,description:'Foto de producto',name:f}});
 const head=new TableRow({cantSplit:true,children:[cell(ws[0],[para([new TextRun({text:'Comparar',bold:true,size:17,color:NAVY})],AlignmentType.LEFT)],0),...P_.map((p,k)=>cell(ws[k+1],[
   para([pic(p[0])]),
   para([new TextRun({text:p[1],bold:true,size:15,color:k===0?'7C410F':NAVY})]),
   para([new TextRun({text:p[2],bold:true,size:20,color:k===0?CU:INK})]),
   para([new TextRun({text:p[3],size:12,color:MUT})]),
 ],k+1,{t:10,b:14}))]});
 return new Table({width:{size:10944,type:WidthType.DXA},columnWidths:ws,layout:TableLayoutType.FIXED,borders:{top:thin,bottom:thin,left:none,right:none,insideHorizontal:thin,insideVertical:none},
  rows:[head,...R_.map(r=>new TableRow({cantSplit:true,children:r.map((c,j)=>cell(ws[j],[para(j===0?[new TextRun({text:c,bold:true,size:15})]:[v(c)],j===0?AlignmentType.LEFT:AlignmentType.CENTER)],j,{t:3,b:3}))}))]});
}
const kids=[
 new Paragraph({heading:HeadingLevel.TITLE,children:[new TextRun({text:'Fresadora PCB conectada: una Roland SRM-20 con IoT',font:'Calibri',size:32,bold:true,color:NAVY})],spacing:{after:0}}),
 new Paragraph({spacing:{after:30},border:{bottom:{style:BorderStyle.SINGLE,size:8,color:CU,space:2}},children:[new TextRun({text:'Propuesta de proyecto · Internet de las Cosas · Otoño 2026 · Mtro. H. David Gasca Reséndiz',color:MUT,size:FS})]}),
 P('Enviar, supervisar y registrar la fabricación de PCB desde el celular, como en una impresora Bambu.',{after:0}),
 H('Arquitectura IoT',40),
 img('a_arquitectura.png','Arquitectura: celular y KiCad se conectan por Wi-Fi a una Raspberry Pi 5 con Node-RED, Mosquitto, MariaDB, servicio CAM y control de corte. La Pi intercambia órdenes y estado por MQTT con un nodo ESP32 con sensores de tapa, vibración y altura, botón de inicio, semáforo y extracción, y envía el corte por USB a la Roland SRM-20.'),
 H('Del proceso original al sistema conectado'),
 img('b_evolucion.png','Comparación de tres etapas: ruta original con FlatCAM descontinuado y VPanel; proceso actual con generador directo y VPanel, con trabajo manual; y sistema IoT con generador en la Raspberry Pi y control desde el celular.'),
 H('Qué hace la máquina en cada PCB (Z0: ajuste manual de altura)'),
 img('c_fresado.png','Secuencia de fresado: pistas y detalle con V-bit, limpieza, acabado y barrenos con fresa de 0.8 mm, pulido con cepillo, contorno con fresa y PCB terminada. Cada cambio de herramienta requiere ajustar la altura Z0.'),
 H('Cómo se usa (maqueta)'),
 img('d_app.png','Maqueta de cuatro pantallas: elegir diseño, revisar vista previa, preparar la máquina paso a paso y seguir el trabajo con pausa y paro.'),
 H('Comparativa: precio y funciones',40),
 cmp(),
 P('**Valor:** convierte una máquina existente en un equipo compartido, guiado y con historial, por una fracción del costo de reemplazarla.',{before:30,after:6}),
 P('**Riesgo:** controlar la SRM-20 por USB desde la Pi sigue en verificación. Si no se logra, una PC con VPanel corta y la arquitectura IoT se mantiene.',{after:6}),
 new Paragraph({spacing:{before:24,after:0,line:160},children:[new TextRun({text:'Precios en USD consultados en noviembre de 2026; pueden cambiar. Costo del proyecto estimado: Raspberry Pi 5 de 8 GB, ESP32 y sensores, sin incluir la fresadora. “—”: no publicado. Fotos: Roland, Bantam Tools, LPKF, Makera; ESP32, Edwiyanto (CC BY-SA 4.0); GY-521, Nevit Dilmen (CC BY-SA 3.0); stack light, Ktm250-1150gs (CC BY-SA 3.0); reed switch, André Karwath (CC BY-SA 2.5).',size:11,color:MUT})]}),
];
const doc=new Document({creator:'',title:'Fresadora PCB conectada',
 styles:{default:{document:{run:{font:'Calibri',size:FS+1,color:INK,language:{value:'es-MX'}}}},
  title:{run:{font:'Calibri',size:32,bold:true,color:NAVY},paragraph:{spacing:{before:0,after:0}}},
  heading2:{run:{font:'Calibri',size:21,bold:true,color:NAVY},paragraph:{spacing:{before:70,after:20},keepNext:true}}},
 numbering:{config:[{reference:'b',levels:[{level:0,format:LevelFormat.BULLET,text:'•',alignment:AlignmentType.LEFT,style:{paragraph:{indent:{left:130,hanging:130}}}}]}]},
 sections:[{properties:{page:{size:{width:12240,height:15840},margin:{top:440,bottom:400,left:648,right:648,header:200,footer:200}}},children:kids}]});
Packer.toBuffer(doc).then(b=>{fs.writeFileSync(path.join(__dirname,'Propuesta_Fresadora_IoT.docx'),b);console.log('ok',b.length)});
