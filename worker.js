importScripts("runtime/pyodide.js","predict.js");
let engine, model, db, key, dispatch;
const database="/home/pyodide/instance/reviewtone.db";
self.classify=text=>JSON.stringify(predict(text,model));

function openStore(){
  return new Promise((resolve,reject)=>{
    const req=indexedDB.open("ReviewToneAgro-v1",1);
    req.onupgradeneeded=()=>req.result.createObjectStore("files");
    req.onsuccess=()=>resolve(req.result);
    req.onerror=()=>reject(req.error);
  });
}
function storage(data){
  return new Promise((resolve,reject)=>{
    const tx=db.transaction("files",data?"readwrite":"readonly");
    const files=tx.objectStore("files");
    const req=data?files.put(data,key):files.get(key);
    tx.oncomplete=()=>resolve(req.result);
    tx.onabort=()=>reject(tx.error);
  });
}
async function file(path){
  const r=await fetch(path);
  if(!r.ok) throw Error(path);
  return r;
}
async function boot(demo){
  key=demo?"examples":"personal";
  const root=new URL("runtime/",self.location.href).href;
  const [py,archive,source,weights,store]=await Promise.all([
    loadPyodide({indexURL:root,packages:["sqlite3","ssl","hashlib"]}),
    file("application.zip").then(r=>r.arrayBuffer()),
    file("bridge.py").then(r=>r.text()),
    file("model.json").then(r=>r.json()),openStore()
  ]);
  engine=py;model=weights;db=store;
  py.unpackArchive(archive,"zip");
  await navigator.locks.request("ReviewTone-"+key,async()=>{
    const saved=await storage();
    py.FS.mkdirTree("/home/pyodide/instance");
    if(saved) py.FS.writeFile(database,saved);
    py.runPython(source);
    dispatch=py.globals.get("dispatch");
    if(!saved){
      py.globals.get("seed")(demo);
      await storage(py.FS.readFile(database));
    }
  });
}
async function request(msg){
  return navigator.locks.request("ReviewTone-"+key,async()=>{
    const fs=engine.FS;
    fs.writeFile(database,await storage());
    const result=dispatch(msg.path,msg.method,msg.type,msg.csrf,msg.body);
    const [status,type,attachment,body]=result.toJs();
    result.destroy();
    const response={status,type,attachment,body};
    if(msg.method==="POST" && status<400){
      if(msg.path==="/api/data/clear"){
        const {backup}=JSON.parse(new TextDecoder().decode(body));
        response.backup=fs.readFile("instance/backups/"+backup);
      }
      if(msg.path!=="/api/models/predict")await storage(fs.readFile(database));
      if(fs.analyzePath("instance/backups").exists){
        for(const f of fs.readdir("instance/backups"))if(f.endsWith(".db"))fs.unlink("instance/backups/"+f);
      }
    }
    return response;
  });
}
self.onmessage=async({data})=>{
  try{
    const result=data.init?await boot(data.demo):await request(data);
    postMessage({id:data.id,result});
  }catch(e){
    console.error(e);
    postMessage({id:data.id,error:String(e)});
  }
};
