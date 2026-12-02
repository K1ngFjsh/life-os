/* Original pixel diorama. Coordinates and scenes are fictional. No images or network are used. */
(() => {
  "use strict";
  const root = document.querySelector("[data-pixel-diary]");
  if (!root) return;
  const canvas = root.querySelector("canvas");
  const live = canvas.getContext("2d");
  if (!live) return;
  const periods = [
    {name:"晨光书屋",home:true,sky:["#a8c1c9","#ced5c6","#f3d5ae"],city:["#a7b5ad","#8e9f99","#788c8c"],light:"#f4d5a8",floor:"#bb9674",shirt:"#8c685a"},
    {name:"在办公室",home:false,sky:["#8db9ca","#b5d5d6","#e2e6d7"],city:["#a6c3c4","#86aaaa","#6e9497"],light:"#c5d4e1",floor:"#909ba8",shirt:"#e1ddd0"},
    {name:"模型工位",home:false,sky:["#aebdc5","#d9c9b5","#f1d3ac"],city:["#bbb7ad","#a1a59e","#87958f"],light:"#e8ceaa",floor:"#c39a72",shirt:"#98704e"},
    {name:"暮色客厅",home:true,sky:["#536882","#8990a3","#c4aaaa"],city:["#8c91a1","#747e91","#56697e"],light:"#b0acac",floor:"#a47f69",shirt:"#a67e61"}
  ];
  const H=216, maxX=160, maxY=135;
  let w=480, origin=243, baseY=69, g=live, period=1, front, back;
  let stretch=1, nextSeed=1;
  const rng=()=>((nextSeed=Math.imul(nextSeed,1664525)+1013904223>>>0)/4294967296);
  const at=(x,y,z=0)=>[Math.round(origin+(x-y)*stretch),Math.round(baseY+(x+y)*0.37-z)];
  function rect(x,y,b,h,color) {
    if(b<=0||h<=0)return;
    g.fillStyle=color;g.fillRect(Math.round(x),Math.round(y),Math.round(b),Math.round(h));
  }
  function line(a,b,color) {
    let [x,y]=a; const dx=Math.abs(b[0]-x),dy=-Math.abs(b[1]-y);
    const sx=x<b[0]?1:-1,sy=y<b[1]?1:-1;let err=dx+dy;
    g.fillStyle=color;
    while(true){g.fillRect(x,y,1,1);if(x===b[0]&&y===b[1])break;
      const twice=2*err;if(twice>=dy){err+=dy;x+=sx;}if(twice<=dx){err+=dx;y+=sy;}}
  }
  function poly(pts,color){
    const min=Math.max(0,Math.min(...pts.map(p=>p[1]))),max=Math.min(H-1,Math.max(...pts.map(p=>p[1])));
    g.fillStyle=color;
    for(let y=min;y<max;y++){
      const cross=[];const mid=y+.5;
      for(let i=0;i<pts.length;i++){const a=pts[i],b=pts[(i+1)%pts.length];
        if((a[1]<=mid&&b[1]>mid)||(b[1]<=mid&&a[1]>mid))
          cross.push(a[0]+(mid-a[1])/(b[1]-a[1])*(b[0]-a[0]));}
      cross.sort((a,b)=>a-b);
      for(let i=0;i+1<cross.length;i+=2){const left=Math.round(cross[i]);g.fillRect(left,y,Math.max(0,Math.round(cross[i+1])-left),1);}
    }
  }
  function floor(x,y,z,b,d,color){poly([at(x,y,z),at(x+b,y,z),at(x+b,y+d,z),at(x,y+d,z)],color);}
  function face(x,y,z,b,h,color,side="y"){
    const a=at(x,y,z),v=side==="y"?[x+b,y]:[x,y+b];
    poly([a,at(...v,z),at(...v,z+h),at(x,y,z+h)],color);
  }
  function box(x,y,z,b,d,h,top,near,side){
    face(x,y+d,z,b,h,near);
    face(x+b,y,z,d,h,side,"x");
    floor(x,y,z+h,b,d,top);
  }
  const wood=["#d5af7e","#a87954","#855c43"], darkWood=["#a97d57","#79543f","#5b453b"];
  const steel=["#849893","#526462","#435454"],ivory=["#e5dac0","#c9bba4","#aa9e8e"];
  function mass(x,y,z,b,d,h,pal){box(x,y,z,b,d,h,...pal);}
  function beam(a,b,c){line(at(...a),at(...b),c);}
  function assetLayer(draw){
    const layer=document.createElement("canvas");layer.width=w;layer.height=H;
    g=layer.getContext("2d");draw();g=live;return layer;
  }
  function cloud(x,y,length,color){
    rect(x,y+4,length,3,color);rect(x+5,y+2,length*.65,4,color);
    rect(x+length*.3,y,length*.35,5,color);rect(x+length*.55,y+1,length*.24,3,color);
  }
  function skyline(sc){
    sc.sky.forEach((c,i)=>rect(0,i===0?0:i===1?36:65,w,i===0?36:i===1?29:H-65,c));
    for(let i=0;i<w/52;i++){const x=Math.floor(rng()*w),y=6+Math.floor(rng()*38);cloud(x,y,17+Math.floor(rng()*31),period===3?"#a2a0ae":"#e1e9dd");}
    const sx=period===3?w-65:Math.round(w*.18),sy=period===3?18:25;
    rect(sx,sy-4,6,11,period===3?"#efe1c1":"#f2e6bc");rect(sx-2,sy-2,10,7,period===3?"#efe1c1":"#f2e6bc");
    if(period===3)rect(sx+4,sy-5,5,7,sc.sky[0]);
    for(let layer=0;layer<3;layer++){
      const horizon=66+layer*16, colors=sc.city;
      for(let x=-15;x<w;){
        const wide=8+Math.floor(rng()*(9+layer*7)),height=12+Math.floor(rng()*(21+layer*7));
        const y=horizon-height;
        rect(x,y,wide,height,colors[layer]);rect(x+2,y-2,Math.max(3,wide-5),2,colors[layer]);
        if(rng()>.72){rect(x+Math.floor(wide/2),y-5,1,4,colors[layer]);rect(x+3,y-4,4,4,colors[layer]);}
        if(layer>0)for(let yy=y+4;yy<horizon-2;yy+=5)for(let xx=x+2;xx<x+wide-1;xx+=4)
          if(rng()>.4)rect(xx,yy,2,2,period===3?(rng()>.5?"#d9bc86":"#a8abba"):layer===2?"#95b2ad":"#b5c9be");
        x+=wide+Math.floor(rng()*4);
      }
      rect(0,horizon,w,H-horizon,colors[layer]);
    }
    rect(0,116,w,H-116,period===3?"#6e7a79":"#aabdb0");
    for(let i=0;i<w/3;i++){const x=Math.floor(rng()*w),y=119+Math.floor(rng()*(H-119));
      rect(x,y,2+Math.floor(rng()*9),1,period===3?"#79847e":"#b8c7b8");}
    // A block-built distant park and its rail give the cutaway a place in the city.
    for(let x=0;x<w;x+=9){const y=109+Math.round(2*Math.sin(x*.06));
      rect(x,y,11,5,period===3?"#5a706c":"#8da795");rect(x+2,y-2,7,4,period===3?"#677a71":"#a0b49e");}
    rect(0,116,w,2,period===3?"#697975":"#a2b1a3");
  }
  const worktop=["#f0f1ec","#c7cbd0","#a9b0b6"];
  const deskFrame=["#8c9294","#626b72","#4a535b"];
  const blackSeat=["#49505a","#343942","#272c35"];
  const workstationPositions=[[44,16],[18,68],[101,22],[85,78]];
  function officeBackdrop(){
    const haze=g.createLinearGradient(0,0,0,H);
    haze.addColorStop(0,"#87939f");haze.addColorStop(.55,"#b9c2cc");haze.addColorStop(1,"#c6cbd0");
    g.fillStyle=haze;g.fillRect(0,0,w,H);
    // Pale reflections on the outside glass; the scene does not use weather.
    for(let k=0;k<w/10;k++){
      const x=Math.floor(rng()*w),y=Math.floor(rng()*43);
      rect(x,y,2+rng()*8,1,"#a3aeb9");
    }
  }
  function carpet(){
    floor(4,5,-5,maxX,maxY,"#a0a9b1");
    mass(-2,-2,-5,maxX+4,maxY+4,5,["#9fa9b0","#899097","#6d7780"]);
    floor(0,0,0,maxX,maxY,"#919ba7");
    for(let y=1;y<maxY-2;y+=4){
      for(let x=1+(y%3);x<maxX-2;x+=5){
        const pos=at(x,y,0);
        rect(pos[0],pos[1],1,1,rng()>.48?"#9ba6b0":"#8994a0");
      }
    }
  }
  function officeWalls(sc){
    const trim=["#e4e7e6","#c8cdd0","#a8b0b8"],height=32;
    mass(-2,-2,0,3,maxY+2,height,trim);mass(-2,-2,0,maxX+2,3,height,trim);
    face(1,0,0,maxY,height,"#e0e2e1","x");face(0,1,0,maxX,height,"#d7dde0");
    face(1,0,0,maxY,3,"#a9b0b8","x");face(0,1,0,maxX,3,"#a5afb9");
    mass(-2,-2,height,3,maxY+2,1,["#f4f4ee","#c5ccd0","#acb3b7"]);
    mass(-2,-2,height,maxX+2,3,1,["#f4f4ee","#c5ccd0","#acb3b7"]);
    // Continuous high windows on the far wall.
    face(4,2,10,150,19,"#a4afba");face(5,2,11,148,17,sc.light);
    for(let i=0;i<23;i++){
      const x=6+i*6,level=4+Math.floor(rng()*8);
      face(x,2,11,4,level,period===1?"#a2b4c5":"#adb5bd");
      if(i%2===0)face(x+1,2,12,1,level-2,"#bdcbd5");
    }
    for(let i=0;i<7;i++)face(5+i*23,2,10,2,19,"#eff0ec");
    mass(1,0,9,maxX-8,4,2,trim);
    // A framed, invented chart on the other wall.
    face(1,15,13,31,15,"#8e969b","x");face(2,16,14,29,13,"#faf9f2","x");
    for(const [u,v,col] of [[20,7,"#8196a6"],[26,5,"#799f92"],[32,8,"#b7866f"]])
      face(2,u,17,2,v,col,"x");
  }
  function workstation(x,y,model){
    floor(x+2,y+2,0,38,18,"#828c96");
    for(const dx of [2,33])for(const dy of [2,13])mass(x+dx,y+dy,0,2,2,15,deskFrame);
    mass(x,y,15,37,17,2,worktop);
    mass(x+4,y+2,17,23,2,12,["#414b53","#26303a","#18232b"]);
    face(x+5,y+4,19,21,8,"#172a36");
    face(x+6,y+4,24,5,1,"#8cbed0");face(x+7,y+4,22,7,1,"#5f8a99");
    face(x+19,y+4,21,6,1,model?"#c8ae7f":"#78ac91");
    mass(x+10,y+5,17,7,2,1,deskFrame);
    mass(x+8,y+8,17,15,4,1,["#b4babd","#929ba3","#75818b"]);
    for(let k=0;k<5;k++)floor(x+9+k*2,y+9,18,1,2,"#68737c");
    mass(x+30,y+10,17,3,3,3,["#708b9b","#455d6a","#364954"]);
    if(model)floor(x+26,y+4,17,7,4,"#dad4b9");
    const cx=x+10,cy=y+18;
    mass(cx+3,cy+4,0,8,6,1,deskFrame);mass(cx+6,cy+5,1,2,2,6,deskFrame);
    mass(cx,cy,7,13,11,2,blackSeat);mass(cx,cy+8,8,13,3,7,blackSeat);
  }
  function seated(x,y,t,variant){
    const cx=x+12,cy=y+16;
    const hair=variant===1?["#9d795f","#795d4d","#6d564c"]:["#564e4a","#403c3a","#343333"];
    const skin=["#e5b68e","#d6a078","#b78363"];
    const shirt=variant===1?["#dce2dd","#bac8c5","#98aaa9"]:["#ece9e1","#d7d3ca","#bdbab5"];
    const step=Math.floor(t*3+variant)%4;
    mass(cx,cy,9,9,6,7,shirt);mass(cx,cy-1,16,9,7,6,skin);
    mass(cx-1,cy-1,22,10,7,2,hair);mass(cx-1,cy-1,19,2,7,3,hair);
    face(cx+4,cy+6,18,1,1,"#4b453d");face(cx+7,cy+6,18,1,1,"#4b453d");
    mass(cx+6,cy-4,12+(step===1?1:0),3,5,2,skin);
    mass(cx+1,cy-2,12+(step===3?1:0),2,4,2,skin);
    if(step===2)floor(x+23,y+9,18,1,2,"#b1c7c6");
  }
  function squarePlant(x,y){
    mass(x,y,0,11,9,6,["#d4c5a7","#ad9d83","#928772"]);
    mass(x+3,y+2,6,3,4,4,["#947b56","#76674e","#625943"]);
    mass(x-2,y-2,8,13,12,7,["#719565","#5c8257","#496d4a"]);
    mass(x+1,y,15,9,8,6,["#84a777","#72986a","#60865a"]);
  }
  function floorboards(sc){
    floor(5,7,-5,maxX,maxY,period===3?"#61716f":"#90a69b");
    box(-2,-2,-5,maxX+4,maxY+4,5,"#d2b692","#987c61","#806e58");
    floor(0,0,0,maxX,maxY,sc.floor);
    const shades=period===3?["#a8846e","#ad8b70","#b18f76","#a27f69"]:["#d3ad83","#cca67d","#d8b68c","#c7a078"];
    for(let y=1;y<maxY;y+=8){
      let offset=-(y%3)*11;
      while(offset<maxX){const xa=Math.max(0,offset),xb=Math.min(maxX,offset+31);
        if(xb>xa){floor(xa,y,0,xb-xa,Math.min(7,maxY-y),shades[Math.floor(rng()*shades.length)]);
          if(xb-xa>13&&rng()>.45)beam([xa+3,y+3,0],[xa+8,y+3,0],period===3?"#997d68":"#b69570");}
        offset+=32;
      }
    }
    if(period!==3)for(let j=0;j<3;j++)floor(7+j*10,28,0,6,86-j*13,"#dfc396");
  }
  function architecture(sc){
    const plaster=period===3?["#d8bca4","#bba695","#a89a96"]:["#eee0c8","#dbceb6","#c6bda9"];
    mass(-3,-3,0,3,maxY+3,47,plaster);mass(-3,-3,0,maxX+3,3,47,plaster);
    // Visible inside faces, timber cap, baseboards and corner pillar.
    face(0,0,0,maxY,47,plaster[1],"x");face(0,0,0,maxX,47,plaster[0]);
    mass(-3,-3,47,4,maxY+3,2,darkWood);mass(-3,-3,47,maxX+3,4,2,darkWood);
    face(1,0,0,maxY,4,"#9f8b71","x");face(0,1,0,maxX,4,"#b09a7b");
    mass(0,0,0,3,3,48,wood);
    const win=(u,z,b,h,c)=>face(1,u,z,b,h,c,"x");
    win(12,10,104,31,"#897e6c");win(14,12,100,27,sc.light);
    for(let i=0;i<19;i++){
      const u=15+i*5,bh=3+Math.floor(rng()*9);win(u,12,4,bh,sc.city[0]);
      if(bh>=7)win(u+1,15,1,2,period===3?"#d6ba90":"#dbe2d4");
    }
    for(let i=0;i<4;i++)win(14+i*25,12,2,28,"#918b77");
    win(14,25,100,1,"#aaa18b");mass(0,11,10,5,105,2,wood);
    if(sc.home){
      for(let i=0;i<3;i++){const u=6+i*4;win(u,8,3,34,["#ba9a7d","#cab092","#a88972"][i]);}
      for(let i=0;i<3;i++)win(112+i*3,8,3,34,["#c5a68a","#b09278","#d6b99b"][i]);
    }
    // Pinned landscape and two small, hand-drawn prints.
    for(const [x,b,h,c] of [[50,25,15,"#94a8a1"],[81,12,16,"#d1ae84"],[97,13,12,"#c9ae98"]]){
      face(x,1,23,b,h,"#806d59");face(x+1,2,24,b-2,h-2,"#f0e4c9");
      face(x+3,2,26,b-6,h-6,c);
      const v=at(x+b*.56,2,25+h*.38);
      line([v[0]-3,v[1]+1],[v[0],v[1]-2],"#6e9083");line([v[0],v[1]-2],[v[0]+3,v[1]+1],"#6e9083");
    }
    const clock=at(137,1,32);
    rect(clock[0]-4,clock[1]-4,8,8,"#8c7965");rect(clock[0]-3,clock[1]-3,6,6,"#f8e9ca");
    line(clock,[clock[0],clock[1]-2],"#62584c");line(clock,[clock[0]+2,clock[1]+1],"#62584c");
  }
  function rug(x,y,b,d,home){
    const border=home?"#996d55":"#637f76", inside=home?"#c49a74":"#86a095";
    floor(x,y,0,b,d,border);floor(x+2,y+2,0,b-4,d-4,home?"#e0c399":"#c7c6a5");
    floor(x+4,y+4,0,b-8,d-8,inside);
    for(let k=8;k<b-6;k+=7){floor(x+k,y+4,0,2,d-8,home?"#bb906d":"#7b968c");}
    for(let k=3;k<d;k+=4){beam([x-2,y+k,0],[x,y+k,0],"#cfba93");beam([x+b,y+k,0],[x+b+2,y+k,0],"#cfba93");}
  }
  function plant(x,y,s=1){
    const p=at(x,y,0),[cx,cy]=p;
    floor(x-5,y-4,0,12,10,"#9d9173");
    mass(x-3*s,y-3*s,0,6*s,6*s,6*s,["#d59b76","#b57e62","#916a55"]);
    mass(x-3.7*s,y-3.7*s,5*s,7.4*s,7.4*s,2*s,["#dbb08a","#c78f6c","#a97659"]);
    const stem=cy-5*s;line([cx,Math.round(stem)],[cx,Math.round(cy-22*s)],"#536d51");
    const leaf=(dx,dy,len,tint)=>{
      const sx=Math.round(cx+dx*s),sy=Math.round(cy-dy*s);
      line([cx,Math.round(stem)],[sx,sy],"#607451");
      rect(sx-len*s/2,sy-2*s,len*s,3*s,tint);
      rect(sx-len*s/2+2*s,sy-3*s,Math.max(1,len-3)*s,3*s,tint);
    };
    leaf(-5,14,8,"#678361");leaf(5,18,8,"#779570");leaf(-3,21,6,"#89a276");
    leaf(5,11,7,"#506d56");leaf(-6,9,6,"#799371");leaf(1,23,4,"#95a877");
  }
  function table(x,y,b,d,z=13){
    floor(x+1,y+2,0,b+2,d+2,"#ae9677");
    for(const dx of [2,b-5])for(const dy of [2,d-5])mass(x+dx,y+dy,0,3,3,z,darkWood);
    mass(x,y,z,b,d,2,wood);
  }
  function books(x,y,z,n,side="y"){
    const inks=["#728f89","#bc875f","#e0bf83","#8e6e67","#d5d0ac","#68818a"];
    let cursor=0;
    for(let i=0;i<n;i++){const width=2+(i%3), height=7+(i*3%5);
      const xx=side==="y"?x+cursor:x, yy=side==="x"?y+cursor:y;
      box(xx,yy,z,side==="y"?width:5,side==="x"?width:5,height,inks[i%6],inks[i%6],"#716e5c");
      if(side==="y")face(xx,yy+5,z+3,width,1,"#c9c2a0");
      cursor+=width+1;}
  }
  function bookcase(x,y,b=42){
    mass(x,y,0,b,10,26,darkWood);
    face(x+2,y+10,3,b-4,20,"#675844");
    for(const h of [2,13,25])mass(x-1,y,h,b+2,12,2,wood);
    books(x+3,y+5,4,Math.floor((b-4)/4));books(x+2,y+5,15,Math.floor((b-5)/4));
    mass(x+1,y+2,27,8,6,2,ivory);mass(x+3,y+3,29,8,5,1,steel);
  }
  function deskLamp(x,y,h){
    mass(x,y,h,5,5,1,steel);
    beam([x+2,y+2,h+1],[x+2,y+2,h+11],"#7e7459");
    beam([x+2,y+2,h+11],[x+8,y+3,h+14],"#8b8264");
    box(x+5,y+2,h+11,7,5,3,"#c9b46e","#a79761","#95895d");
  }
  function mug(x,y,h){
    mass(x,y,h,3,3,3,ivory);face(x+3,y+3,h+1,1.8,1.5,"#e1d6b9");
    floor(x+.5,y+.5,h+3,2,2,"#82715a");
  }
  function office(){
    const veneer=["#d1bb96","#bba47f","#a69172"];
    mass(4,108,0,23,12,16,veneer);
    for(const height of [5,10])face(6,120,height,19,1,"#998b70");
    for(const [index,[x,y]] of workstationPositions.entries())workstation(x,y,index===3&&period===2);
  }
  function home(){
    bookcase(9,7,39);plant(4,118,1.1);
    // A sofa with individually upholstered cushions and a small reading lamp.
    mass(55,6,2,48,20,4,darkWood);
    const cloth=["#a8b7a0","#8a9d8a","#758a7b"];
    mass(55,6,5,48,5,13,cloth);
    for(let i=0;i<3;i++)mass(58+i*14,11,6,13,13,4,cloth);
    mass(54,9,4,4,17,9,cloth);mass(101,9,4,4,17,9,cloth);
    mass(61,12,10,8,4,5,["#d3ad83","#b9926e","#a77f66"]);
    mass(88,12,10,7,4,5,["#829a94","#718982","#657d77"]);
    table(110,13,14,12,10);deskLamp(113,15,12);
    rug(48,56,76,38,true);
    table(65,49,35,16,7);mass(68,52,9,10,6,1,steel);mug(88,53,9);
    table(23,73,29,14,10);
    mass(26,75,12,17,10,2,["#bda07d","#936e54","#7a5e49"]);
    floor(28,77,14,7,6,"#4f5d5d");floor(30,79,14,2,2,"#bea475");
    beam([40,77,15],[37,81,15],"#ebe0be");
    mass(46,74,12,3,6,6,darkWood);
    plant(144,11,1.1);
  }
  function foreground(sc){
    if(!sc.home){
      const lip=["#e5e7e5","#bfc4c7","#a3a9b0"];
      mass(-1,maxY-1,0,42,2,9,lip);
      mass(67,maxY-1,0,maxX-66,2,9,lip);
      mass(maxX-1,0,0,2,maxY,9,lip);
      squarePlant(137,115);
      return;
    }
    // A low storage cabinet and a ficus frame the front edge of the cutaway.
    mass(9,116,0,24,10,8,sc.home?wood:ivory);
    face(11,126,2,9,4,sc.home?"#ab8462":"#9fa699");face(22,126,2,9,4,sc.home?"#ab8462":"#9fa699");
    face(17,126,5,2,1,"#6e7062");face(27,126,5,2,1,"#6e7062");
    mass(12,117,8,8,5,1,steel);mass(13,118,9,8,5,1,ivory);
    plant(147,111,1.12);
    // Cut edge with a projecting timber rail.
    beam([0,maxY+1,-2],[maxX,maxY+1,-2],"#b49775");
    beam([maxX+1,0,-2],[maxX+1,maxY,-2],"#927c64");
  }
  function character(x,y,elapsed,walk,faceRight,shirt,props){
    const [sx,sy]=at(x,y);
    g.save();g.translate(sx,sy);g.scale(faceRight?1:-1,1);
    const stride=walk?Math.floor(elapsed*5)%4:0, breathe=Math.floor(elapsed*.8)%3===1?1:0;
    rect(-5,-1,10,2,"#a18b71");rect(-3,0,7,1,"#a18b71");
    const step=walk?[0,2,0,-2][stride]:0;
    rect(-3,-7,3,6,"#4a5657");rect(1,-7,3,6,"#435151");
    rect(-4-step,-2,4,2,"#454640");rect(1+step,-2,4,2,"#505047");
    g.translate(0,breathe-(walk&&stride%2?1:0));
    rect(-4,-15,8,9,"#485852");rect(-3,-15,7,8,shirt);rect(-3,-15,3,5,"#90a096");
    rect(-3,-15,6,1,"#e4c7a6");rect(-4,-14,2,5,shirt);
    rect(-4,-10,2,3,"#c99878");rect(2,-15,2,6,"#506a64");
    const arm=walk?(stride%2?1:0):(Math.floor(elapsed*2)%5===0?1:0);
    rect(3,-12-arm,3,3,"#b88c6c");rect(5,-12-arm,2,2,"#e0b594");
    rect(-2,-17,4,3,"#bf9274");
    rect(-3,-23,7,7,"#5d5448");rect(-2,-23,6,6,"#deb08a");
    rect(-4,-24,7,3,"#5b5046");rect(-3,-25,6,2,"#695648");
    rect(-4,-22,3,4,"#665448");rect(3,-20,2,2,"#e0b38e");
    if(Math.floor(elapsed*2)%13!==0)rect(2,-21,1,1,"#4f4a42");
    if(props==="book"&&!walk){rect(4,-12,3,4,"#efe0c6");rect(6,-13,3,4,"#9d6c52");}
    g.restore();
  }
  function cat(x,y,elapsed){
    const [px,py]=at(x,y),lift=Math.floor(elapsed*1.7)%4<2?1:0;
    rect(px-4,py-1,10,1,"#aa967c");rect(px-4,py-4,7,3,"#a38970");
    rect(px,py-5,4,4,"#c0a78a");rect(px,py-7,1,3,"#a98d73");rect(px+3,py-7,1,3,"#a98d73");
    rect(px+2,py-4,1,1,"#5f594d");rect(px-6,py-4-lift,3,2,"#947b68");rect(px-6,py-5-lift,1,2,"#947b68");
  }
  function moving(x0,y0,x1,y1,time){
    const phase=time%18, move=phase>4&&phase<8||phase>12&&phase<16;
    const a=phase<=4?0:phase<8?(phase-4)/4:phase<12?1:phase<16?1-(phase-12)/4:0;
    return {x:x0+(x1-x0)*a,y:y0+(y1-y0)*a,walk:move,right:phase<12};
  }
  function render(time){
    const sc=periods[period];g=live;g.imageSmoothingEnabled=false;
    g.drawImage(back,0,0);
    if(!sc.home){
      for(let i=0;i<3;i++){
        const [x,y]=workstationPositions[i];
        seated(x,y,time,i);
      }
      // The fourth workstation is usually empty. A model maker walks in the afternoon.
      if(period===2){
        const char=moving(69,68,92,81,time+2);
        character(char.x,char.y,time,char.walk,char.right,sc.shirt,null);
      }
    }else{
      const char=period===0?moving(68,38,46,64,time+1):moving(52,79,85,65,time+3);
      character(char.x,char.y,time,char.walk,char.right,sc.shirt,period===0?"book":null);
      cat(91,78,time);
      if(period===3){
        const p=at(35,76,22),phase=Math.floor(time*2)%6;
        if(phase<4){rect(p[0]+phase,p[1]-phase,2,1,"#c4b393");rect(p[0]+1+phase,p[1]-phase-2,1,2,"#c4b393");}
      }
    }
    g.drawImage(front,0,0);
  }
  let lastWidth=0, frame=0, lastTime=null, lastPaint=-Infinity, clock=0;
  const reduced=window.matchMedia("(prefers-reduced-motion: reduce)");
  let paused=reduced.matches, shown=true;
  const motion=root.querySelector("[data-motion]");
  const where=root.querySelector("[data-location]");
  const buttons=[...root.querySelectorAll("[data-period]")];
  function rebuild(){
    const bounds=canvas.getBoundingClientRect();
    w=Math.max(218,Math.round(H*(bounds.width||480)/(bounds.height||180)));
    canvas.width=w;canvas.height=H;
    stretch=Math.min(1.12,Math.max(.63,(w-18)/(maxX+maxY+4)));origin=Math.round((w-(maxX-maxY)*stretch)/2);baseY=85;
    const sc=periods[period];nextSeed=sc.home?57383:19111;
    if(!sc.home){
      stretch=Math.min(1.2,(w+34)/(maxX+maxY));
      origin=Math.round((w-(maxX-maxY)*stretch)/2);baseY=77;
    }
    back=assetLayer(()=>{
      if(sc.home){skyline(sc);floorboards(sc);architecture(sc);home();}
      else {officeBackdrop();carpet();officeWalls(sc);office();}
    });
    front=assetLayer(()=>foreground(sc));render(clock);
  }
  function tick(now){
    frame=0;if(!shown||paused||document.hidden)return;
    if(lastTime!==null)clock+=Math.min((now-lastTime)/1000,.16);
    lastTime=now;
    if(now-lastPaint>=92){render(clock);lastPaint=now;}
    frame=requestAnimationFrame(tick);
  }
  function playback(){
    if(frame)cancelAnimationFrame(frame);frame=0;lastTime=null;
    motion.setAttribute("aria-pressed",String(paused));
    const action=paused?"播放场景动画":"暂停场景动画";
    motion.setAttribute("aria-label",action);motion.title=action;
    if(!paused&&shown&&!document.hidden)frame=requestAnimationFrame(tick);
  }
  function select(index){
    period=index;clock=0;lastTime=null;lastPaint=-Infinity;
    const sc=periods[index];
    where.textContent=sc.name;
    root.querySelector("[data-current-period]").textContent=["晨间读书","专注办公","制作模型","唱片时间"][index];
    root.querySelector("[data-period-range]").textContent=["08:20–10:40","10:40–15:10","15:10–17:45","20:30–21:15"][index];
    canvas.setAttribute("aria-label","原创等距像素画："+sc.name+"。"+(sc.home?"人物在沙发、书架和唱机旁活动，地毯上有一只猫。":"人物在灰色地毯的开放办公室里使用电脑、整理模型。"));
    buttons.forEach((b,i)=>b.setAttribute("aria-pressed",String(i===index)));
    rebuild();
  }
  buttons.forEach((b,i)=>b.addEventListener("click",()=>select(i)));
  motion.addEventListener("click",()=>{paused=!paused;playback();});
  reduced.addEventListener("change",event=>{paused=event.matches;playback();});
  document.addEventListener("visibilitychange",playback);
  const observeSize=()=>{const cw=canvas.clientWidth;if(cw!==lastWidth){lastWidth=cw;rebuild();}};
  if("ResizeObserver" in window)new ResizeObserver(observeSize).observe(canvas);
  else window.addEventListener("resize",observeSize);
  if("IntersectionObserver" in window)new IntersectionObserver(([entry])=>{shown=entry.isIntersecting;playback();}).observe(root);
  const clockDisplay=root.querySelector("[data-scene-clock]");
  function localTime(){
    const now=new Date(),hh=String(now.getHours()).padStart(2,"0"),mm=String(now.getMinutes()).padStart(2,"0");
    clockDisplay.textContent=hh+":"+mm;clockDisplay.dateTime=hh+":"+mm;
  }
  let clockTimer;
  function syncClock(){
    window.clearTimeout(clockTimer);
    if(!document.hidden){localTime();clockTimer=window.setTimeout(syncClock,60020-Date.now()%60000);}
  }
  document.addEventListener("visibilitychange",syncClock);
  window.addEventListener("pageshow",syncClock);
  window.addEventListener("pagehide",()=>window.clearTimeout(clockTimer));
  syncClock();
  select(1);playback();
})();
