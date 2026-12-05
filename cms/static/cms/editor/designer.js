"use strict";
document.addEventListener("DOMContentLoaded",()=>{
  const editors=[];
  document.querySelectorAll("textarea[data-code-language]").forEach(textarea=>{
    const container=document.createElement("div");container.className="cms-ace-editor";container.setAttribute("aria-label",textarea.labels?.[0]?.textContent || textarea.name);textarea.after(container);
    const editor=ace.edit(container);editor.session.setMode("ace/mode/"+textarea.dataset.codeLanguage);editor.session.setUseWorker(false);editor.session.setUseWrapMode(true);editor.setValue(textarea.value,-1);editor.setReadOnly(textarea.disabled);editor.setOptions({fontSize:14,showPrintMargin:false});
    editor.session.on("change",()=>{textarea.value=editor.getValue();textarea.dispatchEvent(new Event("input",{bubbles:true}));});textarea.hidden=true;editors.push(editor);new ResizeObserver(()=>editor.resize()).observe(container);
  });
  const theme=()=>editors.forEach(editor=>editor.setTheme(document.documentElement.classList.contains("dark")?"ace/theme/tomorrow_night":"ace/theme/github"));theme();new MutationObserver(theme).observe(document.documentElement,{attributes:true,attributeFilter:["class"]});
});
