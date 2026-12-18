"use strict";
document.addEventListener("DOMContentLoaded", () => {
  const zone=document.getElementById("cms-upload-form"), input=document.getElementById("cms-file-upload");
  if(zone){
    zone.addEventListener("dragover",event=>{event.preventDefault();zone.classList.add("cms-drop-active");});
    zone.addEventListener("dragleave",()=>zone.classList.remove("cms-drop-active"));
    zone.addEventListener("drop",event=>{
      event.preventDefault();zone.classList.remove("cms-drop-active");
      if(!event.dataTransfer.files.length){showSummary({ok:[],errors:["No files were dropped. Drop files from your computer or choose them."]});return;}
      input.files=event.dataTransfer.files;zone.requestSubmit();
    });
    // The server takes at most 20 files per request: a larger selection (an icon set) is sent in batches.
    zone.addEventListener("submit",async event=>{
      const files=[...input.files], size=20;
      if(files.length<=size)return;
      event.preventDefault();
      const button=zone.querySelector("button"), token=zone.querySelector("[name=csrfmiddlewaretoken]").value, summary={ok:[],errors:[]};
      button.disabled=true;
      for(let start=0;start<files.length;start+=size){
        button.textContent=`Uploading ${start+1}–${Math.min(start+size,files.length)} of ${files.length}…`;
        const data=new FormData();data.append("csrfmiddlewaretoken",token);data.append("action","upload");
        files.slice(start,start+size).forEach(file=>data.append("files",file));
        try{
          const response=await fetch(location.href,{method:"POST",body:data,credentials:"same-origin"});
          const page=new DOMParser().parseFromString(await response.text(),"text/html");
          if(!response.ok)summary.errors.push(`Files ${start+1}–${Math.min(start+size,files.length)}: the server answered ${response.status}.`);
          page.querySelectorAll(".errorlist li").forEach(item=>summary.errors.push(item.textContent.trim()));
          page.querySelectorAll("li").forEach(item=>{const text=item.textContent.trim();if(text.startsWith("Uploaded "))summary.ok.push(text);});
        }catch(error){summary.errors.push(`Files ${start+1}–${Math.min(start+size,files.length)} were not sent: ${error.message}`);}
      }
      try{sessionStorage.setItem("cms-upload-summary",JSON.stringify(summary));}catch(error){}
      location.assign(location.pathname+location.search);
    });
    try{const stored=sessionStorage.getItem("cms-upload-summary");if(stored){sessionStorage.removeItem("cms-upload-summary");showSummary(JSON.parse(stored));}}catch(error){}
  }
  function showSummary(summary){
    const box=document.createElement("div");box.className="cms-upload-summary";box.setAttribute("role","status");
    if(summary.ok.length){const p=document.createElement("p");p.textContent=`Uploaded ${summary.ok.length} file${summary.ok.length===1?"":"s"}.`;box.append(p);
      summary.ok.filter(text=>text.includes("Removed")).forEach(text=>{const note=document.createElement("p");note.textContent=text;box.append(note);});}
    if(summary.errors.length){const list=document.createElement("ul");list.className="errorlist";summary.errors.forEach(text=>{const li=document.createElement("li");li.textContent=text;list.append(li);});box.append(list);}
    zone.before(box);
  }
  document.querySelectorAll("[data-select-image]").forEach(button=>button.addEventListener("click",()=>{
    const form=document.getElementById("cms-media-picker");form.querySelector("[name=selected]").value=button.dataset.selectImage;form.querySelector("[name=clear]").checked=false;form.requestSubmit();
  }));
  // One step with JS: the browser dialog replaces the server confirmation panel (the no-JS fallback).
  document.querySelectorAll("form[data-confirm-delete]").forEach(form=>form.addEventListener("submit",event=>{
    if(!window.confirm(`Delete ${form.dataset.confirmDelete} permanently?`)){event.preventDefault();return;}
    form.querySelector("[name=action]").value="confirm_delete";
  }));
  document.querySelectorAll("[data-copy-url]").forEach(button=>button.addEventListener("click",async()=>{
    const url=new URL(button.dataset.copyUrl,location.href).href,status=document.getElementById("cms-copy-status");
    try {await navigator.clipboard.writeText(url);status.textContent="URL copied.";}
    catch {button.closest("article").querySelector(".cms-file-url").select();status.textContent="Clipboard unavailable. Copy the selected URL manually.";}
  }));
});
