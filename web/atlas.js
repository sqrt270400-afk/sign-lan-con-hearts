// The visual plate never feeds the gesture recognizer or the assistant.
(() => {
  const plates = [
    ["Adiantum", "capillus-veneris", "铁线蕨", "凤尾蕨科", "Pteridaceae", "细长的叶轴上，扇形小叶向两侧展开。"],
    ["Ginkgo", "biloba", "银杏", "银杏科", "Ginkgoaceae", "叶脉从柄端向外散开，在扇面上反复分叉。"],
    ["Salix", "babylonica", "垂柳", "杨柳科", "Salicaceae", "枝条向下垂落，狭长叶片之间露出细窄的蓝。"]
  ];
  const get = id => document.getElementById(id);
  let index = 0;
  const query = get("plate-search");
  const detail = get("plate-detail");
  const print = get("plant");
  const number = i => "PL. 0" + (i+1);
  const rows = plates.map(([genus,species,cn,family,latin],i) => {
    const row = document.createElement("li");
    row.innerHTML = '<span class="code"></span><button></button><span></span><span></span><small></small>';
    const [num,link,name,group] = row.children;
    num.textContent = number(i);
    link.textContent = genus+" "+species;
    link.onclick = () => {
      turn(i);
      get("plate-next").focus({preventScroll:true});
      print.parentElement.scrollIntoView({block:"start"});
    };
    name.textContent = cn;
    group.textContent = family+" · "+latin;
    get("plate-list").append(row);
    return row;
  });
  function filter() {
    const value = query.value.trim().toLowerCase();
    let count = 0;
    rows.forEach((row,i) => {
      row.hidden = !plates[i].slice(0,5).join(" ").toLowerCase().includes(value);
      if (!row.hidden) count++;
    });
    get("plate-count").textContent = count ? count+" / "+plates.length+" 张" : "无匹配图版，请清除筛选";
  }
  function zoom(on) {
    detail.setAttribute("aria-pressed",String(on));
    detail.textContent = on ? "查看全株" : "查看细节";
    print.classList.toggle("detail",on);
  }
  function turn(n) {
    index = (n+plates.length)%plates.length;
    const [genus,species,name,family,latin,note] = plates[index];
    zoom(false);
    print.src = "/static/plate-"+index+".jpg";
    print.alt = name+"数字蓝晒："+note;
    get("plate-no").textContent = number(index)+" / 03";
    get("plate-family").textContent = latin;
    get("plate-genus").textContent = genus;
    get("plate-species").textContent = species;
    get("plate-cn").textContent = name;
    get("plate-note").textContent = note;
    rows.forEach((row,i) => {
      row.lastElementChild.textContent = i===index ? "当前" : "";
      row.setAttribute("aria-current",String(i===index));
    });
  }
  get("plate-prev").onclick = () => turn(index-1);
  get("plate-next").onclick = () => turn(index+1);
  detail.onclick = () => zoom(!print.classList.contains("detail"));
  query.oninput = filter;
  get("plate-clear").onclick = () => { query.value=""; filter(); query.focus(); };
  turn(0);
  filter();
})();
