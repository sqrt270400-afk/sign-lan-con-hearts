// Compare coarse motion energy, not identities, filenames or a predicted word.
(() => {
  const references = [{"word":"医生","vector":[0,0,0,0,0,0,0,0,4,8,0,0,0,0,7,5,0,0,0,0,9,0,0,0,0,8,59,1,2,0,0,54,20,0,8,0,0,0,0,0,0,0,0,0,2,5,0,0,0,0,31,66,0,0,0,2,39,255,5,0,0,7,69,150,68,0,0,0,0,165,117,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,22,2,0,0,0,0,13,2,0,0,0,0,9,0,0,0,0,3,1,0,0,0,0,8,15,0,0,0,0,11,7,1,0,0,2,15,89,4,0,0,21,173,152,73,0,0,62,106,68,113,0,0,0,1,0,0,0,0,0,6,10,0,0,0,0,8,7,0,0,0,1,0,0,2,0,0,6,3,0,13,0,0,75,10,0,10,0]},{"word":"帮助","vector":[0,0,0,1,0,0,0,0,1,2,0,0,0,6,16,19,3,0,3,12,9,11,5,7,21,4,99,34,14,18,111,237,240,246,244,146,0,0,3,1,0,0,0,0,8,9,2,0,0,2,30,19,7,0,5,10,137,127,58,21,86,163,178,101,121,101,59,88,116,87,91,80,0,0,0,0,0,0,0,0,0,0,0,0,0,0,1,0,0,0,0,0,2,0,1,0,19,10,3,0,5,7,9,12,1,0,4,5,0,0,0,0,0,0,0,0,0,0,0,0,0,4,19,4,1,0,0,7,102,103,25,2,23,122,150,106,68,18,38,62,41,6,49,71,0,0,1,2,0,0,0,0,4,8,2,0,0,1,9,14,1,0,0,6,40,23,0,0,3,16,103,84,21,1,52,208,183,255,139,69]}];
  const out = document.getElementById("motion-result");
  const video = document.getElementById("hidden-camera-video");
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 48;
  const ctx = canvas.getContext("2d", {willReadFrequently:true});
  let history = [], last, time = -1, handle;
  function stop() {
    if (video.cancelVideoFrameCallback) video.cancelVideoFrameCallback(handle);
    else clearInterval(handle);
  }
  function sample(_, meta) {
    motion(meta.mediaTime);
    if (!video.paused && !video.ended) handle=video.requestVideoFrameCallback(sample);
  }
  function reset() {
    stop();
    history = [];
    last = null;
    time = -1;
    ctx.clearRect(0,0,48,48);
    out.textContent = "等待连续画面";
  }
  function motion(current) {
    if (video.readyState < 2 || Math.floor(current*8+.02) <= time || video.seeking) return;
    time = Math.floor(current*8+.02);
    const side = Math.min(video.videoWidth,video.videoHeight);
    if (!side) return;
    ctx.drawImage(video,(video.videoWidth-side)/2,(video.videoHeight-side)/2,side,side,0,0,48,48);
    const data = ctx.getImageData(0,0,48,48).data;
    const gray = new Uint8Array(48*48), cells = new Float32Array(36);
    for (let i=0; i<gray.length; i++) {
      gray[i]=(data[i*4]+2*data[i*4+1]+data[i*4+2])/4;
      if (last) cells[Math.floor(i/384)*6+Math.floor(i%48/8)] += Math.max(0,Math.abs(gray[i]-last[i])-9);
    }
    const prev = last;
    last = gray;
    if (!prev) return;
    history.push(cells);
    if (history.length>28) history.shift();
    if (history.length<9) {
      out.textContent = "比对动作中…";
      return;
    }
    // Match short overlapping windows at different speeds against five time bins.
    const scores = references.map(({word,vector}) => {
      let best = 0;
      // Allow a dropped frame near either end, including partially filled bins.
      for (let count=9; count<=history.length+3; count++) {
        for (let shift=-2; shift<=2; shift++) {
          const sample = new Float32Array(180);
          for (let t=0; t<Math.min(count,history.length); t++) {
            const bin=Math.floor((t+shift)*5/count);
            if (bin<0 || bin>=5) continue;
            const offset=bin*36;
            history[Math.max(0,history.length-count)+t].forEach((x,i)=>sample[offset+i]+=x);
          }
          const dot = sample.reduce((sum,x,i)=>sum+x*vector[i],0);
          if (sample.reduce((a,b)=>a+b,0)>1200*count)
            best = Math.max(best,dot/(Math.hypot(...sample)*Math.hypot(...vector)));
        }
      }
      return {word,score:best};
    }).sort((a,b)=>b.score-a.score);
    const top=scores[0];
    out.textContent = top.score>.76 && top.score-scores[1].score>.07
      ? "较像「"+top.word+"」· 相似度 "+Math.round(top.score*100)+"%" : "暂无明显匹配";
  }
  video.addEventListener("playing",()=>{
    stop();
    motion(video.currentTime);
    if (video.requestVideoFrameCallback) handle=video.requestVideoFrameCallback(sample);
    else handle=setInterval(()=>motion(video.currentTime),40);
  });
  video.addEventListener("pause",stop);
  video.addEventListener("seeking",reset);
  video.addEventListener("emptied",reset);
  video.addEventListener("ended",()=>{
    stop();
    if (history.length<9) out.textContent="画面太短，请重播";
  });
})();
