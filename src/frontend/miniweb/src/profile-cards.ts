import type { Annual } from "./types";

type TemporalResponse = {
  rango:{desde:string;hasta:string};
  tiempos_ms:{total:number};
  totales:{artistas_distintos:number;canciones_distintas:number;albumes_distintos:number};
  tops:Record<string,Array<[string,number]>>;
};
const number = new Intl.NumberFormat("es-ES",{maximumFractionDigits:2}).format;
const percent = (v:number)=>number(v)+" %";
const dateLabel = (iso:string)=>new Date(iso+"T12:00:00").toLocaleDateString("es-ES",{dateStyle:"medium"});

type Design = { labels: Record<string,string>; colors: string[]; axes: Record<string,number> };
const ink="#0a0c12", white="#fafaff", muted="#c0c6d6";

function paint(canvas:HTMLCanvasElement, profile:Annual, data:TemporalResponse|undefined,
               kind:string, design:Design) {
  const c=canvas.getContext("2d")!;
  const {labels,colors,axes}=design;
  const best=profile.personalidades?.[0];
  const accent=best?.color??colors[axes[profile.perfil]]??"#51e88c";
  const text=(value:string,x:number,y:number,size:number,color=white,width=940,weight=650)=>{
    const font=()=>{c.font=weight+" "+size+"px Sora, sans-serif";};
    font();
    while(size>34&&c.measureText(value).width>width){size-=2;font();}
    if(c.measureText(value).width>width){
      const letters=Array.from(value);
      while(letters.length&&c.measureText(letters.join("")+"…").width>width)letters.pop();
      value=letters.join("")+"…";
    }
    c.fillStyle=color;c.fillText(value,x,y);
  };
  const line=(y:number)=>{
    c.fillStyle="#ffffff36";c.fillRect(70,y,940,2);
  };
  const partial=!profile.desde.endsWith("-01-01")||!profile.hasta.endsWith("-12-31");
  const year=String(profile.anio);
  c.fillStyle=ink;c.fillRect(0,0,1080,1920);
  const glow=c.createRadialGradient(960,210,0,960,210,1030);
  glow.addColorStop(0,accent+"83");glow.addColorStop(1,accent+"00");
  c.fillStyle=glow;c.fillRect(0,0,1080,1920);
  // Surcos del disco y etiqueta central.
  c.save();c.translate(920,163);c.rotate(-.27);
  for(let i=0;i<34;i++){
    c.beginPath();c.arc(0,0,106+i*9,.74,5.6);
    c.strokeStyle=accent+(i%6===0?"a1":"52");c.lineWidth=i%6===0?4:2;c.stroke();
  }
  c.fillStyle=accent;c.beginPath();c.arc(0,0,88,0,Math.PI*2);c.fill();
  c.fillStyle=ink;c.beginPath();c.arc(0,0,18,0,Math.PI*2);c.fill();c.restore();
  text("InstantWrapped",70,108,43,white);
  text(year,62,325,196,accent);
  text(partial?dateLabel(profile.desde)+" – "+dateLabel(profile.hasta)+"  ·  Año parcial":"Mi año en música",74,403,37,muted);
  line(468);

  if(kind==="summary"&&data){
    text(profile.perfil,68,586,90,white,693);
    if(best)text(number(best.puntos)+" / 100",786,580,46,accent,225);
    const totals:[string,number][]=[
      ["Minutos",Math.round(data.tiempos_ms.total/60000)],["Escuchas válidas",profile.evidencia.escuchas_validas],
      ["Días activos",profile.evidencia.dias_activos],["Artistas",data.totales.artistas_distintos],
      ["Canciones",data.totales.canciones_distintas],["Álbumes",data.totales.albumes_distintos]
    ];
    totals.forEach(([label,value],i)=>{
      const x=70+i%3*320,y=713+Math.floor(i/3)*130;
      text(number(value),x,y,64,accent,300);
      text(label,x,y+48,34,muted,310);
    });
    line(950);
    Object.entries(labels).forEach(([key,name],i)=>{
      const x=70+i%2*495,y=1040+Math.floor(i/2)*108;
      const v=(profile.intensidades??profile.indicadores)[key];
      text(key==="repeticion"?"Repetición":name,x,y,36,white,265);
      c.save();c.textAlign="right";
      text(typeof v==="number"?percent(v*100):"—",x+440,y,36,colors[i],175);
      c.restore();
      c.fillStyle="#ffffff26";c.fillRect(x,y+24,440,9);
      if(typeof v==="number"){c.fillStyle=colors[i];c.fillRect(x,y+24,440*v,9);}
    });
    line(1362);
    const leaders=[
      ["Artista",data.tops.artistas_reproducciones[0]?.[0]],
      ["Canción",data.tops.canciones_reproducciones[0]?.[0]],
      ["Álbum",data.tops.albumes_reproducciones?.[0]?.[0]]
    ] as const;
    leaders.forEach(([label,title],i)=>{
      const y=1464+i*114;
      text(label,70,y,38,accent,205);
      text(title??"Sin datos",292,y,53,white,714);
    });
  }else{
    text(profile.perfil,62,625,130,white);
    if(best)text(number(best.puntos)+" / 100 puntos",70,710,56,accent);
    else if(profile.secundario)text("+ "+profile.secundario,70,710,64,accent);
    if(kind==="identity"){
      const values=Object.keys(labels).map(key=>(profile.intensidades??profile.indicadores)[key]);
      const point=(i:number,r:number)=>[540+Math.sin(i*Math.PI/3)*r,1050-Math.cos(i*Math.PI/3)*r] as const;
      for(const r of [60,120,180,240]){
        c.beginPath();for(let i=0;i<6;i++)c.lineTo(...point(i,r));
        c.closePath();c.strokeStyle="#ffffff45";c.lineWidth=3;c.stroke();
      }
      values.forEach((_,i)=>{
        c.beginPath();c.moveTo(540,1050);c.lineTo(...point(i,240));c.strokeStyle=colors[i];c.lineWidth=3;c.stroke();
        const [x,y]=point(i,291);c.textAlign="center";text("0"+(i+1),x,y+12,35,colors[i]);c.textAlign="left";
      });
      c.beginPath();
      values.forEach((v,i)=>{
        const next=values[(i+1)%6];
        if(typeof v!=="number"||typeof next!=="number")return;
        c.moveTo(...point(i,v*240));c.lineTo(...point(i+1,next*240));
      });
      c.strokeStyle=accent;c.lineWidth=9;c.stroke();
      values.forEach((v,i)=>{
        if(typeof v==="number"){
          c.fillStyle=white;c.beginPath();c.arc(...point(i,v*240),12,0,Math.PI*2);c.fill();
        }
        const x=70+(i%2)*495,y=1438+Math.floor(i/2)*116;
        const name=Object.keys(labels)[i]==="repeticion"?"Repetición":Object.values(labels)[i];
        text("0"+(i+1)+"  "+name,x,y,34,colors[i],448);
        text(typeof v==="number"?percent(v*100):"Sin datos",x,y+59,49);
      });
    }else if(data){
      text(number(Math.round(data.tiempos_ms.total/60000)),62,938,166,accent);
      text("minutos de música",72,1007,51);
      text(number(profile.evidencia.escuchas_validas)+" escuchas válidas  ·  "+
        number(profile.evidencia.dias_activos)+" días activos",72,1098,40,muted);
      line(1165);
      text("Mis artistas más escuchados",70,1257,42,accent);
      const artists=data.tops.artistas_reproducciones.slice(0,3);
      artists.forEach(([title],i)=>{
        const y=1344+i*83;
        text("0"+(i+1),70,y,41,accent);
        text(title,172,y,51,white,830);
      });
      if(!artists.length)text("Sin datos para esta categoría",70,1344,43,muted);
      text("Mi canción más escuchada",70,1632,42,accent);
      text(data.tops.canciones_reproducciones[0]?.[0]??"Sin datos",70,1722,58);
    }
  }
  line(1790);
  text("TakeChi",70,1870,42);
  c.save();
  c.textAlign="right";
  text("CUCURUCHA94",1010,1870,42,accent,580);
  c.restore();
}

export function initProfileCards(root:HTMLElement,labels:Design["labels"],
                                 colors:string[],axes:Design["axes"]){
  const get=<T extends HTMLElement=HTMLElement>(name:string)=>root.querySelector<T>("[data-card-"+name+"]")!;
  const dialog=get<HTMLDialogElement>("dialog"),canvas=get<HTMLCanvasElement>("preview");
  const kind=get<HTMLSelectElement>("kind");
  const download=get<HTMLButtonElement>("download"),share=get<HTMLButtonElement>("share");
  const status=get("status"),retry=get("retry");
  let annual:Annual, data:TemporalResponse|undefined, file:File|undefined, pending:AbortController|undefined;
  async function render(){
    pending?.abort();
    const controller=new AbortController();
    pending=controller;
    const {signal}=controller;
    const timeout=setTimeout(()=>controller.abort(),15000);
    file=undefined;download.disabled=true;share.hidden=true;retry.hidden=true;
    canvas.style.visibility="hidden";
    status.textContent="Preparando la vista previa…";
    try{
      if(kind.value!=="identity"&&!data){
        const query=new URLSearchParams({desde:annual.desde,hasta:annual.hasta,granularidad:"mes",limite_top:"5"});
        const response=await fetch("/api/v1/analisis/temporal?"+query,{signal,credentials:"same-origin"});
        if(!response.ok)throw new Error();
        const result:TemporalResponse=await response.json();
        if(signal.aborted)return;
        if(!result?.tops||result.rango.desde!==annual.desde||result.rango.hasta!==annual.hasta)throw new Error();
        data=result;
      }
      await document.fonts.ready;
      if(signal.aborted)return;
      paint(canvas,annual,data,kind.value,{labels,colors,axes});
      const blob=await new Promise<Blob|null>(resolve=>canvas.toBlob(resolve,"image/png"));
      if(signal.aborted)return;
      if(!blob)throw new Error();
      const slug=kind.value==="identity"?"identidad":kind.value==="summary"?"resumen-completo":"resumen";
      file=new File([blob],"instantwrapped-"+annual.anio+"-"+slug+".png",{type:"image/png"});
      canvas.setAttribute("aria-label","Vista previa de "+slug+" de "+annual.anio);
      canvas.style.visibility="visible";download.disabled=false;
      share.hidden=!(typeof navigator.share==="function"&&navigator.canShare?.({files:[file]}));
      status.textContent=kind.value==="identity"?"Incluye tu perfil y los seis indicadores, sin nombres de artistas ni canciones.":
        kind.value==="summary"?"Reúne tu personalidad, seis totales, seis rasgos y el artista, la canción y el álbum con más reproducciones. Un guion indica que falta historial.":
        "Muestra tu perfil, minutos, escuchas válidas y días activos. Destaca los tres artistas y la canción con más reproducciones.";
    }catch{
      if(pending!==controller)return;
      status.textContent="No se pudo preparar la tarjeta. Prueba de nuevo o selecciona Identidad musical.";
      retry.hidden=false;
    }finally{clearTimeout(timeout);}
  }
  download.onclick=()=>{
    if(!file)return;
    const a=document.createElement("a");
    a.download=file.name;a.href=URL.createObjectURL(file);a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),30000);
  };
  share.onclick=async()=>{
    if(!file)return;
    try{await navigator.share({files:[file]});}
    catch(error){if(!(error instanceof DOMException&&error.name==="AbortError"))status.textContent="No se pudo compartir. Puedes descargar el PNG.";}
  };
  dialog.onclose=()=>{pending?.abort();pending=undefined;file=undefined;data=undefined;canvas.getContext("2d")?.clearRect(0,0,1080,1920);};
  kind.onchange=retry.onclick=render;
  return {open(item:Annual){
    annual=item;kind.value="identity";get("year").textContent=String(item.anio);
    dialog.showModal();void render();
  }};
}
