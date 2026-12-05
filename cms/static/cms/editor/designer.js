"use strict";
document.addEventListener("DOMContentLoaded",()=>{
  const editors=[];
  document.querySelectorAll("textarea[data-code-language]").forEach(textarea=>{
    const container=document.createElement("div");container.className="cms-ace-editor";container.setAttribute("aria-label",textarea.labels?.[0]?.textContent || textarea.name);textarea.after(container);
    const editor=ace.edit(container);editor.session.setMode("ace/mode/"+textarea.dataset.codeLanguage);editor.session.setUseWorker(false);editor.session.setUseWrapMode(true);editor.setValue(textarea.value,-1);editor.setReadOnly(textarea.disabled);editor.setOptions({fontSize:14,showPrintMargin:false});
    editor.session.on("change",()=>{textarea.value=editor.getValue();textarea.dispatchEvent(new Event("input",{bubbles:true}));});textarea.hidden=true;editors.push(editor);new ResizeObserver(()=>editor.resize()).observe(container);
    if(textarea.dataset.codeLanguage === "json"){
      const message=document.createElement("p"),button=document.createElement("button");message.setAttribute("role","status");message.className="cms-json-status";button.type="button";button.textContent="Format JSON";button.className="cms-action";container.after(message);message.after(button);
      const check=()=>{try{JSON.parse(editor.getValue());message.textContent="Valid JSON";message.style.color="";return true;}catch(error){message.textContent="Invalid JSON: "+error.message;message.style.color="#b91c1c";return false;}};
      button.disabled=textarea.disabled;button.addEventListener("click",()=>{if(check())editor.setValue(JSON.stringify(JSON.parse(editor.getValue()),null,2),-1);});editor.session.on("change",check);
      try{editor.setValue(JSON.stringify(JSON.parse(editor.getValue()),null,2),-1);}catch(error){}check();
    }
  });
  const theme=()=>editors.forEach(editor=>editor.setTheme(document.documentElement.classList.contains("dark")?"ace/theme/tomorrow_night":"ace/theme/github"));theme();new MutationObserver(theme).observe(document.documentElement,{attributes:true,attributeFilter:["class"]});
});
