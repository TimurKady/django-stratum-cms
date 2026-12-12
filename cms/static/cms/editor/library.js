"use strict";
document.addEventListener("DOMContentLoaded", () => {
  const zone=document.getElementById("cms-upload-form"), input=document.getElementById("cms-file-upload");
  if(zone){
    zone.addEventListener("dragover",event=>{event.preventDefault();zone.classList.add("cms-drop-active");});
    zone.addEventListener("dragleave",()=>zone.classList.remove("cms-drop-active"));
    zone.addEventListener("drop",event=>{event.preventDefault();zone.classList.remove("cms-drop-active");input.files=event.dataTransfer.files;zone.requestSubmit();});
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
