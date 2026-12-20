// Node.js counterpart of generate.py. Layout and routing use 10px grid units.
import { writeFileSync, realpathSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { readText, cells, diagrams, element, writeXml } from './diagram-io.mjs';

const globalTypes = ['route53','client','waf','cloudfront','iam'];
const sharedTypes = ['igw','alb'];
const zonal = ['nat','ec2','rds'];
const extra = {
  lambda:['Lambda','#ED7100'], api_gateway:['API Gateway','#E7157B'],
  dynamodb:['DynamoDB','#C925D1'], sqs:['SQS','#E7157B'],
  sns:['SNS','#E7157B'], ecs:['ECS','#ED7100']
};
const supported = new Set([...globalTypes,...sharedTypes,...zonal,...Object.keys(extra),'s3','cloudwatch','secrets']);
const dirs = [[1,0],[-1,0],[0,-1],[0,1]];
const spaCoords = {client:[8,32],route53:[8,16],cloudfront:[16,32],s3:[28,16],
  api_gateway:[28,32],lambda:[40,32],dynamodb:[52,32],cloudwatch:[40,16]};
const preferred = {'cloudfront,s3':[0,-1],'s3,cloudfront':[-1,0],'client,cloudwatch':[-1,0],
  'cloudwatch,api_gateway':[-1,0],'cloudwatch,lambda':[0,1],'cloudwatch,dynamodb':[1,0]};

function check(ok, message) {
  if (!ok) throw new Error(message);
}
function fields(obj, allowed) {
  check(obj && typeof obj === 'object' && !Array.isArray(obj),'Expected an object');
  for (const k of Object.keys(obj)) check(allowed.split(' ').includes(k),'Unsupported field: '+k);
}
function parse(spec) {
  fields(spec,'nodes edges region asg');
  const {nodes,edges,region='ap-northeast-1',asg=false} = spec;
  check(Array.isArray(nodes) && nodes.length && Array.isArray(edges),'Expected nonempty nodes and an edges array');
  check(typeof asg==='boolean' && typeof region==='string' && /^[a-z0-9-]+$/.test(region),'Invalid asg or region');
  const seen = new Set(), index = new Map();
  function reserve(id) {
    check(typeof id==='string' && /^[a-zA-Z][\p{L}\p{N}_.-]*$/u.test(id) && !seen.has(id),'Invalid or duplicate ID: '+id);
    seen.add(id);
  }
  for (const n of nodes) {
    fields(n,'id type az subnet role');
    const {id,type,az,subnet,role}=n;
    reserve(id);
    check(supported.has(type),'Unknown service '+type);
    if (zonal.includes(type)) check(az,id+' requires az');
    if ('az' in n) check(typeof az==='string' && /^[\w-]+$/.test(az) && ![...globalTypes,...sharedTypes].includes(type),'Invalid AZ for '+id);
    if ('subnet' in n) check(az && ['public','private'].includes(subnet),'Invalid subnet for '+id);
    if ('role' in n) check(type==='rds' && ['primary','standby'].includes(role),'Invalid RDS role for '+id);
    index.set(id,n);
  }
  const links = edges.map((e,i)=>{
    fields(e,'id source target dashed');
    const {id='edge-'+(i+1),source,target,dashed=false}=e;
    reserve(id);
    check(source!==target && index.has(source) && index.has(target) && typeof dashed==='boolean',
      'Invalid connection '+source+' -> '+target);
    return {id,source,target,dashed};
  }).sort((a,b)=>a.dashed-b.dashed);
  const types = new Set(nodes.map(n=>n.type));
  const spa = !asg && types.size===nodes.length && nodes.every(n=>!n.az && Object.hasOwn(spaCoords,n.type))
    && ['client','cloudfront','s3','api_gateway','lambda','dynamodb'].every(t=>types.has(t));
  return {nodes,index,links,region,asg,spa};
}

function layout({nodes,index,links,region,asg,spa}) {
  const boxes = new Map();
  function put(id,kind,parent,x,y,w=4,h=4,label=null) {
    boxes.set(id,{id,kind,parent,x,y,w,h,label});
  }
  const title = 'Region ('+region+')';
  if (spa) {
    put('_region','region','1',24,4,36,36,title);
    for (const {id,type} of nodes) put(id,type,globalTypes.includes(type)?'1':'_region',...spaCoords[type]);
    return boxes;
  }
  // Stable topological order with input order as the tie-breaker for cycles.
  const pending = new Map(nodes.map(n=>[n.id,new Set()]));
  for (const e of links) if (!e.dashed) pending.get(e.target).add(e.source);
  const outside=[], shared=[], top=[], zones=new Map();
  while (pending.size) {
    const id=([...pending].find(([,deps])=>!deps.size) ?? pending.entries().next().value)[0];
    pending.delete(id);
    for (const deps of pending.values()) deps.delete(id);
    const n=index.get(id);
    if (n.az) {
      if (!zones.has(n.az)) zones.set(n.az,{public:[],private:[]});
      zones.get(n.az)[n.subnet ?? (n.type==='nat'?'public':'private')].push(n);
    } else if (globalTypes.includes(n.type)) outside.push(n);
    else if (sharedTypes.includes(n.type)) shared.push(n);
    else top.push(n);
  }
  const rows=[...zones.values()], vpc=rows.length || shared.length;
  const topY=vpc?12:8, vy=top.length?topY+8:8;
  const framed=asg || nodes.some(n=>n.role), height=framed?20:12, pitch=height+12;
  let rx=8;
  for (const pair of [['route53','client'],['waf','cloudfront'],[null,'iam']]) {
    const lanes=pair.map(t=>outside.filter(n=>n.type===t));
    for (let i=0;i<Math.max(...lanes.map(l=>l.length));i++,rx+=8) {
      lanes.forEach((lane,j)=>{
        const n=lane[i];
        if (!n) return;
        const y=n.type==='iam' && rows.length ? vy+pitch*rows.length :
          j && !lanes[0][i] && !vpc ? topY : 4+j*12;
        put(n.id,n.type,'1',rx,y);
      });
    }
  }
  check(!asg || rows.length,'asg requires EC2 instances');
  if (!vpc && !top.length) return boxes;
  const vx=rx+4, ax=vx+(shared.length?20:4);
  const rank=n=>n.type==='ec2'?0:n.type==='rds'?2:1;
  const columns=['public','private'].map(name=>{
    const lists=rows.map(row=>row[name].sort((a,b)=>rank(a)-rank(b)));
    const count=Math.max(0,...lists.map(l=>l.length));
    const sizes=Array.from({length:count},(_,i)=>lists.some(l=>l[i]?.role || (asg && l[i]?.type==='ec2'))?16:4);
    const inset=asg && lists.filter(l=>l.some(n=>n.type==='ec2')).length>1?16:4;
    const width=count ? Math.max(16,sizes.reduce((a,b)=>a+b,0)+4*(count+1))+inset-4 : 0;
    return {name,sizes,inset,width};
  });
  const aw=Math.max(32,columns.reduce((sum,c)=>sum+c.width,columns.every(c=>c.width)?12:8));
  const vw=rows.length?ax-vx+aw+4:24, gap=framed?8:12;
  const vh=4+Math.max(pitch*rows.length,gap*shared.length);
  let cursor=4;
  const positions=top.map(n=>{
    const half=({secrets:6,cloudwatch:4,api_gateway:4,dynamodb:4,lambda:3})[n.type]??2;
    const x=Math.floor((cursor+half+1)/4)*4;
    cursor=x+half+3;
    return x;
  });
  const rw=4*Math.ceil(Math.max(20,vpc?vw+8:0,cursor,(positions.at(-1)??0)+8)/4);
  put('_region','region','1',rx,4,rw,vpc?vy+vh:12,title);
  top.forEach((n,i)=>put(n.id,n.type,'_region',rx+positions[i],topY));
  if (vpc) put('_vpc','vpc','_region',vx,vy,vw,vh);
  shared.sort((a,b)=>sharedTypes.indexOf(a.type)-sharedTypes.indexOf(b.type))
    .forEach((n,i)=>put(n.id,n.type,'_vpc',vx+8,vy+4+i*gap));
  [...zones.keys()].sort().forEach((zone,i)=>{
    const ay=vy+4+i*pitch, az='_az'+i;
    put(az,'az1','_vpc',ax,ay,aw,pitch-4,'Availability Zone ('+zone+')');
    let sx=ax+4;
    for (const {name,width,inset,sizes} of columns) {
      const list=zones.get(zone)[name], group=az+name;
      if (list.length) put(group,name==='public'?'pub1':'priv1',az,sx,ay+4,width,height);
      let left=sx+inset;
      list.forEach((n,j)=>{
        let x=left+(sizes[j]===16?4:0), parent=group;
        const y=ay+4+(height-4)/2;
        left+=sizes[j]+4;
        if (n.role) {
          x+=4;
          parent='_db'+n.id;
          put(parent,'db-primary',group,x-8,y-4,16,12,'RDS ('+n.role+')');
        }
        put(n.id,n.type,parent,x,y);
      });
      if (width) sx+=width+4;
    }
  });
  if (asg) {
    const members=nodes.filter(n=>n.type==='ec2').map(n=>boxes.get(n.id));
    check(new Set(members.map(b=>b.x)).size===1,'asg requires EC2 instances aligned in one subnet column');
    const x=members[0].x, ys=members.map(b=>b.y), lo=Math.min(...ys), hi=Math.max(...ys);
    check(!nodes.some(n=>{
      const b=boxes.get(n.id);
      return n.type!=='ec2' && b.x===x && lo<=b.y && b.y<=hi;
    }),'Non-member in ASG column');
    put('_asg','asg','_vpc',x-4,lo-4,16,hi-lo+12);
  }
  const last=top.at(-1);
  if (rows.length && ['secrets','cloudwatch'].includes(last?.type)) {
    const b=boxes.get(last.id);
    for (const e of links) if (e.target===last.id && index.get(e.source).type==='ec2')
      b.x=Math.max(b.x,Math.min(rx+rw-8,boxes.get(e.source).x+16));
  }
  return boxes;
}

function assignPorts({links,spa},boxes) {
  const sides=new Map(), ports=new Map();
  for (const {id,source,target} of links) {
    for (const [a,b] of [[source,target],[target,source]]) {
      const {kind,x,y}=boxes.get(a), other=boxes.get(b);
      const pair=[kind,other.kind];
      const want=spa && (preferred[pair] ?? (pair.includes('cloudwatch') && !pair.includes('s3') && [0,-1]));
      let best;
      for (const dir of dirs) {
        const [dx,dy]=dir;
        if (dy===1 && a===source) continue;
        if (dy===-1 && [...boxes.values()].some(g=>g.w>4 && g.y+4===y && g.x<=x && x<g.x+16)) continue;
        const key=[a,dx,dy].join(), count=sides.get(key)?.length??0;
        if (count>=3) continue;
        let score=dx*(other.x-x)+dy*(other.y-y)-count*12;
        if (dx===1 && ((kind==='igw' && other.x>x) ||
            (kind==='rds' && other.kind==='rds' && x===other.x))) score+=Math.abs(other.y-y)+20;
        if (want && String(want)===String(dir)) score+=100;
        if (!best || score>best.score || (score===best.score && (dx>best.dx || (dx===best.dx && dy>best.dy))))
          best={score,key,dx,dy,order:dx?other.y:other.x};
      }
      check(best,'No free ports on '+a);
      if (!sides.has(best.key)) sides.set(best.key,[]);
      sides.get(best.key).push({...best,id,node:a,x,y});
    }
  }
  for (const group of sides.values()) {
    group.sort((a,b)=>a.order-b.order || (a.id<b.id?-1:1));
    group.forEach(({id,node,x,y,dx,dy},i)=>{
      const offset=[[],[2],[1,3],[1,2,3]][group.length][i];
      const u=dx?2+2*dx:offset, v=dx?offset:2+2*dy;
      ports.set([id,node].join(),{edge:id,node,cell:[x+u,y+v+(dy===1?3:0)],direction:[dx,dy],fraction:[u/4,v/4]});
    });
  }
  return ports;
}

const step=([x,y],[dx,dy],n=1)=>[x+n*dx,y+n*dy];
const distance=([x,y],[u,v])=>Math.abs(x-u)+Math.abs(y-v);
const compare=(a,b)=>{
  for (let i=0;i<a.length;i++) if (a[i]!==b[i]) return a[i]-b[i];
  return 0;
};
const coords=s=>s.split(',').map(Number);

// Binary heap ordered by estimated cost, actual cost, position and direction.
class Queue {
  items=[];
  push(item) {
    const a=this.items;
    let i=a.length;
    while (i>0) {
      const parent=(i-1)>>1;
      if (compare(a[parent],item)<=0) break;
      a[i]=a[parent];
      i=parent;
    }
    a[i]=item;
  }
  pop() {
    const a=this.items, first=a[0], last=a.pop();
    if (!a.length) return first;
    let i=0;
    while (2*i+1<a.length) {
      let j=2*i+1;
      if (j+1<a.length && compare(a[j+1],a[j])<0) j++;
      if (compare(last,a[j])<=0) break;
      a[i]=a[j];
      i=j;
    }
    a[i]=last;
    return first;
  }
}

class Router {
  obstacles=new Map();
  segments=new Set();
  used=new Set();
  short=new Set();
  right=0;
  bottom=0;
  constructor(boxes,ports) {
    for (const {kind,x,y,w,h,label} of boxes.values()) {
      this.right=Math.max(this.right,x+w+8);
      this.bottom=Math.max(this.bottom,y+h+8);
      if (w===4) {
        this.block('icon',x-1,y-1,x+5,y+5);
        const pad=kind==='rds'?1:kind==='ec2'?2:4;
        this.block('label',x-pad,y+4,x+4+pad,y+6);
      } else {
        const title=({'db-primary':13,priv1:11,pub1:11,az1:24})[kind]??Math.max(16,(label??'').length+1);
        this.block('heading',x,y,x+Math.min(w,title),y+3);
        for (const i of [x,x+w]) for (let j=y;j<y+h;j++) this.reserve([i,j],[i,j+1]);
        for (const j of [y,y+h]) for (let i=x;i<x+w;i++) this.reserve([i,j],[i+1,j]);
      }
    }
    for (const {cell,direction} of ports.values()) {
      if ([...boxes.values()].some(b=>b.kind==='rds' && cell[0]===b.x+4 && b.y<cell[1] && cell[1]<b.y+4))
        this.short.add(String(cell));
      for (let i=0;i<this.approach(cell);i++) this.block('port',...step(cell,direction,i));
    }
  }
  approach(p) { return this.short.has(String(p))?2:3; }
  block(kind,left,top,right=left,bottom=top) {
    for (let x=left;x<=right;x++) for (let y=top;y<=bottom;y++) {
      const key=String([x,y]);
      if (!this.obstacles.has(key)) this.obstacles.set(key,new Set());
      this.obstacles.get(key).add(kind);
    }
  }
  segment(a,b) { return compare(a,b)<0?a+';'+b:b+';'+a; }
  reserve(a,b) { this.segments.add(this.segment(a,b)); }
  outside([x,y]) { return x<0 || y<0 || x>this.right || y>this.bottom; }
  snapshot(reached=[],frontier=[],start,end) {
    const marks={icon:'I',label:'L',heading:'H',port:'P'};
    const grid=new Map(), blocked={};
    for (const p of reached) grid.set(String(p),'+');
    for (const p of this.used) grid.set(p,'o');
    for (const [key,kinds] of this.obstacles) for (const kind of kinds) {
      (blocked[kind]??=[]).push(coords(key));
      grid.set(key,marks[kind]);
    }
    for (const {to} of frontier) if (!this.outside(to) && !grid.has(String(to))) grid.set(String(to),'!');
    if (start) grid.set(String(start),'S').set(String(end),'T');
    const lines=[];
    for (let y=0;y<=this.bottom;y++) {
      let line='';
      for (let x=0;x<=this.right;x++) line+=grid.get(String([x,y]))??'.';
      lines.push(line);
    }
    return {bounds:[0,0,this.right,this.bottom],blocked,reached,frontier,grid_origin:[0,0],grid:lines,
      reserved_segments:[...this.segments].map(s=>s.split(';').map(coords)),
      legend:{I:'icon',L:'label',H:'heading',P:'port','.':'open','+':'reached',o:'previous route','!':'rejected move',S:'search start',T:'search target'}};
  }
  route(first,last,debug) {
    const {cell:p,direction:out}=first, {cell:q,direction:back}=last;
    if ([4,5].some(n=>!distance(step(p,out,n),q) && !distance(step(q,back,n),p))) return [];
    const start=step(p,out,this.approach(p)), end=step(q,back,this.approach(q));
    const queue=new Queue(), costs=new Map(), prev=new Map();
    queue.push([0,0,...start,...out]);
    costs.set(String([start,out]),0);
    let best=Infinity, finish;
    while (queue.items.length) {
      const [estimate,cost,x,y,dx,dy]=queue.pop();
      if (estimate>=best) break;
      const pos=[x,y], state=String([x,y,dx,dy]);
      if (costs.get(state)!==cost) continue;
      if (!distance(pos,end)) {
        const total=cost+2*Number(dx!==-back[0] || dy!==-back[1]);
        if (total<best) { best=total; finish=state; }
        continue;
      }
      for (const dir of dirs) {
        const next=step(pos,dir), key=String(next);
        if (this.obstacles.has(key) || this.segments.has(this.segment(pos,next)) || this.outside(next)) continue;
        const price=cost+1+2*Number(dx!==dir[0] || dy!==dir[1])+2*Number(this.used.has(key));
        const nextState=String([next,dir]);
        if (price>=(costs.get(nextState)??Infinity)) continue;
        costs.set(nextState,price);
        prev.set(nextState,state);
        queue.push([price+distance(next,end),price,...next,...dir]);
      }
    }
    if (!finish) {
      if (debug) {
        const reached=[...new Set([...costs.keys()].map(k=>k.split(',').slice(0,2).join()))].map(coords);
        const frontier=[], rejections={};
        for (const from of reached) for (const dir of dirs) {
          const to=step(from,dir), reasons=[...(this.obstacles.get(String(to))??[])];
          if (this.segments.has(this.segment(from,to))) reasons.push('reserved_segment');
          if (this.outside(to)) reasons.push('bounds');
          if (reasons.length) frontier.push({from,to,reasons});
          for (const r of reasons) rejections[r]=(rejections[r]??0)+1;
        }
        const closest=reached.reduce((a,b)=>distance(a,end)<=distance(b,end)?a:b);
        debug.failure={edge:first.edge,source:first.node,target_node:last.node,ports:[p,q],start,target:end,closest,rejections};
        debug.routing=this.snapshot(reached,frontier,start,end);
      }
      throw new Error(first.edge+' ('+first.node+' -> '+last.node+'): No clear route between '+p+' and '+q+'. Run with --debug for the grid.');
    }
    const path=[];
    for (let state=finish;state;state=prev.get(state)) path.push(coords(state).slice(0,2));
    path.reverse();
    path.forEach((point,i)=>{
      this.used.add(String(point));
      if (i) this.reserve(path[i-1],point);
    });
    const points=[p,...path,q];
    return path.filter((_,i)=>points[i][0]!==points[i+2][0] && points[i][1]!==points[i+2][1]);
  }
}

function add(parent,name,attributes={}) {
  const child=element(name,Object.fromEntries(Object.entries(attributes).map(([k,v])=>[k,String(v)])));
  parent.children.push(child);
  return child;
}
const fraction=n=>Number.isInteger(n)?n.toFixed(1):String(n);

export function generate(spec,debug) {
  const graph=parse(spec), boxes=layout(graph);
  if (debug) debug.boxes=[...boxes.values()].map(({id,kind,parent,x,y,w,h,label})=>({id,kind,parent,rect:[x,y,w,h],label}));
  const ports=assignPorts(graph,boxes), router=new Router(boxes,ports);
  if (debug) { debug.ports=[...ports.values()]; debug.routes=[]; }
  const template=readText(new URL('../examples/multi-az-web.drawio',import.meta.url));
  const templates=new Map(cells(diagrams(template)[0]).map(c=>[c.attributes.id,c.attributes]));
  const doc=element('mxfile');
  const page=add(doc,'diagram',{name:'AWS'});
  const model=add(page,'mxGraphModel',{grid:1,gridSize:10,page:0,background:'#FFFFFF'});
  const root=add(model,'root');
  add(root,'mxCell',{id:0});
  add(root,'mxCell',{id:1,parent:0});
  for (const {id,kind,parent,x,y,w,h,label} of boxes.values()) {
    const key=extra[kind]?'ec2a':({nat:'nat1',ec2:'ec2a',rds:'rdsprimary'}[kind]??kind);
    let {value,style}=templates.get(key);
    if (extra[kind]) {
      const [name,color]=extra[kind];
      value=name;
      style=style.replace('mxgraph.aws4.ec2;','mxgraph.aws4.'+kind+';').replaceAll('#ED7100',color);
    }
    const cell=add(root,'mxCell',{id,vertex:1,parent,value:label??value,style});
    if (kind==='asg') cell.attributes.awsGroupMembers=graph.nodes.filter(n=>n.type==='ec2').map(n=>n.id).join();
    const origin=boxes.get(parent)??{x:0,y:0};
    add(cell,'mxGeometry',{x:(x-origin.x)*10,y:(y-origin.y)*10,width:w*10,height:h*10,as:'geometry'});
  }
  for (const {id,source,target,dashed} of graph.links) {
    const first=ports.get([id,source].join()), last=ports.get([id,target].join());
    const corners=router.route(first,last,debug);
    if (debug) debug.routes.push({edge:id,source,target,corners});
    let [u,v]=last.fraction, dest=target;
    if (v===1) {
      dest='_anchor'+id;
      const anchor=add(root,'mxCell',{id:dest,vertex:1,parent:target,awsLabelAnchorFor:target,style:templates.get('dns-anchor').style});
      const geo=add(anchor,'mxGeometry',{x:u,y:1,width:2,height:2,relative:1,as:'geometry'});
      add(geo,'mxPoint',{x:-1,y:28,as:'offset'});
      u=0.5;
    }
    const [a,b]=first.fraction.map(fraction), [dx,dy]=first.direction;
    const style='edgeStyle=orthogonalEdgeStyle;rounded=1;arcSize=8;jumpStyle=arc;jumpSize=6;endArrow=block;endFill=1;strokeColor=#000000;'
      +'exitX='+a+';exitY='+b+';exitPerimeter=0;exitDx='+dx+';exitDy='+dy+';'
      +'entryX='+fraction(u)+';entryY='+fraction(v)+';entryPerimeter=0;dashed='+Number(dashed)+';';
    const edge=add(root,'mxCell',{id,source,target:dest,style,edge:1,parent:1});
    const geo=add(edge,'mxGeometry',{relative:1,as:'geometry'});
    if (corners.length) {
      const points=add(geo,'Array',{as:'points'});
      const clearance=router.approach(first.cell)===2 && router.approach(last.cell)===2 &&
        corners.length===2 && corners[0][0]===corners[1][0]?3:0;
      for (const [x,y] of corners) add(points,'mxPoint',{x:10*x+clearance,y:10*y});
    }
  }
  if (debug) debug.routing=router.snapshot();
  return writeXml(doc)+'\n';
}

function main(args) {
  const usage='Usage: node generate.js input.json [output.drawio] [--debug]';
  if (args.includes('--help') || args.includes('-h')) return console.log(usage);
  const debug=args.includes('--debug')?{}:undefined;
  const paths=args.filter(s=>s!=='--debug');
  try {
    check(paths.length>=1 && paths.length<=2 && (debug || paths[1]) && !paths.some(s=>s.startsWith('-')),usage);
    const xml=generate(JSON.parse(readText(paths[0])),debug);
    if (paths[1]) writeFileSync(paths[1],xml,{flag:'wx'});
    if (debug) console.log(JSON.stringify({status:'ok',...debug},null,2));
  } catch (err) {
    if (debug) console.log(JSON.stringify({status:'error',error:err.message,...debug},null,2));
    console.error('generate.js: '+err.message);
    process.exitCode=2;
  }
}
if (process.argv[1] && realpathSync(process.argv[1])===fileURLToPath(import.meta.url)) main(process.argv.slice(2));
