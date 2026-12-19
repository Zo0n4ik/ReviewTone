"use strict";
const worker=new Worker("worker.js");
const pending=new Map();
let sequence=0, pageVersion=0, charts=[];
const demo=localStorage.getItem("reviewtone-workspace")!=="personal";
function failure(error){
  console.error(error);
  document.querySelector("#failure")?.remove();
  const el=document.createElement("div");
  el.id="failure";
  el.textContent="Не удалось выполнить операцию. Проверьте доступ к хранилищу браузера и обновите страницу. ";
  const button=document.createElement("button");
  button.textContent="Закрыть";
  button.onclick=()=>el.remove();
  el.append(button);
  document.body.append(el);
}
worker.onerror=failure;
worker.onmessage=({data})=>{
  const task=pending.get(data.id);
  pending.delete(data.id);
  if(data.error)task.reject(Error(data.error));
  else task.resolve(data.result);
};
function send(msg){
  return new Promise((resolve,reject)=>{
    msg.id=++sequence;
    pending.set(msg.id,{resolve,reject});
    worker.postMessage(msg);
  });
}
function save(blob,name){
  const a=document.createElement("a");
  a.href=URL.createObjectURL(blob);
  a.download=name;
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),60000);
}
function route(url){
  const u=new URL(url,location.origin);
  if(u.origin!==location.origin||u.pathname.startsWith("//"))throw Error("Invalid local route");
  return u.pathname+u.search;
}
async function localRequest(url,options={}){
  const req=new Request(new URL(url,location.origin),options);
  const result=await send({path:route(req.url),method:req.method,type:req.headers.get("content-type")||"",
    csrf:document.querySelector('meta[name="csrf-token"]').content,body:new Uint8Array(await req.arrayBuffer())});
  if(result.backup)save(new Blob([result.backup]),"before-clear.db");
  return new Response(result.body,{status:result.status,headers:{"Content-Type":result.type,"Content-Disposition":result.attachment}});
}
function currentPath(){
  return location.hash.startsWith("#/")?location.hash.slice(1):"/";
}
function navigate(url){
  const path=route(url);
  if(currentPath()===path)return refresh();
  location.hash=path;
}
function observeChart(draw,element){
  const chart=new ResizeObserver(draw);
  chart.observe(element);
  charts.push(chart);
}
async function download(url,options){
  try{
    const r=await localRequest(url,options);
    if(!r.ok)throw Error("Export failed");
    const filename=r.headers.get("Content-Disposition").match(/filename="?([^";]+)/i);
    save(await r.blob(),filename?.[1]||"reviewtone.csv");
  }catch(e){failure(e)}
}
async function refresh(){
  const version=++pageVersion;
  try{
    const path=currentPath();
    if(!/^\/(import|reviews|products|issues|recommendations|reports|reports\/print|ml-lab|settings)?(\?|$)/.test(path))return navigate("/");
    const r=await localRequest(path);
    const doc=new DOMParser().parseFromString(await r.text(),"text/html");
    if(version!==pageVersion)return;
    if(!doc.title)throw Error("Page unavailable");
    charts.forEach(c=>c.disconnect());
    charts=[];
    document.onkeydown=null;
    document.title=doc.title;
    document.querySelector('meta[name="csrf-token"]').content=doc.querySelector('meta[name="csrf-token"]')?.content||"";
    document.body.replaceWith(doc.body);
    const change=document.querySelector("#switch-db");
    if(change){
      change.textContent=demo?"Перейти к своим данным":"Открыть демобазу";
      change.onclick=()=>{
        localStorage.setItem("reviewtone-workspace",demo?"personal":"demo");
        location.replace(location.pathname+"#/");
        location.reload();
      };
    }
    bindPage();
    window.scrollTo(0,0);
  }catch(e){failure(e)}
}
document.addEventListener("click",e=>{
  const a=e.target.closest("a");
  if(!a || a.origin!==location.origin || a.hasAttribute("download"))return;
  e.preventDefault();
  if(a.getAttribute("href")==="#main")return document.querySelector("main")?.scrollIntoView();
  if(/^\/(sample\/|reports\/export\/|imports\/)/.test(a.pathname))return download(a.href);
  navigate(a.href);
});
document.addEventListener("submit",e=>{
  if(e.defaultPrevented)return;
  e.preventDefault();
  const form=e.target;
  if(form.method==="post")return download(form.action,{method:"POST",body:new FormData(form)});
  const path=form.getAttribute("action")||currentPath().split("?")[0];
  navigate(path+"?"+new URLSearchParams(new FormData(form)));
});
send({init:true,demo}).then(()=>{
  window.addEventListener("hashchange",refresh);
  return refresh();
}).catch(failure);
