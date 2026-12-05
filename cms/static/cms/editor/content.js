"use strict";
document.addEventListener("DOMContentLoaded", () => {
  if (window.matchMedia("(max-width:700px)").matches) {
    const tree = document.querySelector(".cms-pages details");
    if (tree) tree.open = false;
  }
  const search = document.getElementById("cms-page-search");
  search?.addEventListener("input", () => document.querySelectorAll(".cms-page-link").forEach(link => {link.hidden = !link.textContent.toLowerCase().includes(search.value.toLowerCase());}));
  let dragged;
  function submitOrder(list) {
    const form = document.getElementById(list.dataset.form);
    if (!form) return;
    list.querySelectorAll(":scope > .cms-sort-row").forEach(row => {
      const input = document.createElement("input"); input.type="hidden"; input.name="order"; input.value=row.dataset.id; form.append(input);
    });
    form.requestSubmit();
  }
  document.querySelectorAll(".cms-sort-list").forEach(list => {
    list.addEventListener("click", event => {
      const button=event.target.closest("button[data-step]");
      if (!button || button.closest(".cms-sort-list") !== list) return;
      const row=button.closest(".cms-sort-row"), up=button.dataset.step==="-1";
      const sibling=up?row.previousElementSibling:row.nextElementSibling;
      if (!sibling) return;
      if(up) list.insertBefore(row,sibling); else list.insertBefore(sibling,row);
      submitOrder(list);
    });
    list.addEventListener("dragstart", event => {
      if(event.target.closest(".cms-sort-list")!==list) return;
      dragged=event.target.closest(".cms-sort-row"); dragged.classList.add("cms-dragging"); event.dataTransfer.setData("text/plain",dragged.dataset.id); event.stopPropagation();
    });
    list.addEventListener("dragover", event => {if(dragged?.parentElement===list){event.preventDefault();event.stopPropagation();}});
    list.addEventListener("drop", event => {
      if(dragged?.parentElement!==list || event.target.closest(".cms-sort-list")!==list) return;
      event.preventDefault(); event.stopPropagation(); const row=event.target.closest(".cms-sort-row");
      if(row && row!==dragged){const rect=row.getBoundingClientRect();list.insertBefore(dragged,event.clientY>rect.top+rect.height/2?row.nextSibling:row);submitOrder(list);}
    });
    list.addEventListener("dragend",()=>{dragged?.classList.remove("cms-dragging");dragged=null;});
  });
  document.querySelectorAll("[data-preview-width]").forEach(button=>button.addEventListener("click",()=>document.querySelector(".cms-preview-frame").classList.toggle("cms-mobile",button.dataset.previewWidth==="mobile")));
});
