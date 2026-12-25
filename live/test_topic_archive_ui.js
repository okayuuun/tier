'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const s=fs.readFileSync(__dirname+'/public/main.js','utf8');

const start=s.indexOf("let archiveAutoRequested=''");
const end=s.indexOf('function changeRound(',start);
assert(start>0&&end>start);
let currentTime=1000, room={code:'ABC123',matchNo:4,game:'tier',phase:'compose'};
const sent=[],ctx={
 room,topicDraft:null,Date:{now:()=>currentTime},Math,JSON,Number,
 NKM:{games:()=>[]},document:{getElementById:()=>null},
 action:(label,handler,cls)=>'<button onclick="'+handler+'">'+label+'</button>',
 esc:s=>String(s??'').replaceAll('<','&lt;').replaceAll('>','&gt;'),
 send:x=>sent.push(x),error:x=>{throw Error(x)},render(){},
};
vm.createContext(ctx);
vm.runInContext(s.slice(start,end),ctx);
let html=vm.runInContext('topicForm()',ctx);
assert(html.includes('みんなの過去のお題から引く'));
assert(html.includes('用意された例題を引く'));
assert(html.includes('この問題セットを提出する'));
vm.runInContext('loadArchivedTopic()',ctx);
assert.equal(sent.length,1);
assert.equal(sent[0].type,'archive_example');
assert.equal(sent[0].exclude,null);
vm.runInContext('loadArchivedTopic()',ctx);
assert.equal(sent.length,1,'rapid duplicate requests should not replace edits');
currentTime+=600;
vm.runInContext('getTopicDraft().archiveId=42;loadArchivedTopic()',ctx);
assert.equal(sent.at(-1).exclude,42,'redraw should request a different stored topic');
vm.runInContext('getTopicDraft().archiveNotice="お題帳から使っています";',ctx);
assert(vm.runInContext('topicForm()',ctx).includes('お題帳から使っています'));
ctx.room={code:'ABC123',matchNo:5,game:'tier',phase:'compose'};
assert.equal(vm.runInContext('getTopicDraft().archiveId',ctx),null,'new match resets archive selection');

// Test example packet rendering. Only the active room/match should accept it.
const packetStart=s.indexOf("if(obj.type==='example'){");
const packetEnd=s.indexOf("if(obj.type!=='state')return;",packetStart);
assert(packetStart>0&&packetEnd>packetStart);
let painted=0;
ctx.render=()=>{painted++};
ctx.room={code:'ABC123',matchNo:7,game:'tier',phase:'compose'};
const handler='function onPacket(obj){'+s.slice(packetStart,packetEnd)+'}';
vm.runInContext(handler,ctx);
vm.runInContext(`onPacket({type:'example',game:'tier',matchNo:7,source:'archive',
 archiveId:103,archiveCount:18,config:{title:'今日食べたいもの',
 items:['寿司','カレー','うどん','ラーメン','パスタ']}})`,ctx);
assert.equal(vm.runInContext('getTopicDraft().title',ctx),'今日食べたいもの');
assert.equal(vm.runInContext('getTopicDraft().archiveId',ctx),103);
assert(vm.runInContext('getTopicDraft().archiveNotice',ctx).includes('18件'));
assert.equal(painted,1);
vm.runInContext(`onPacket({type:'example',game:'tier',matchNo:6,source:'archive',
 archiveId:201,archiveCount:99,config:{title:'別のラウンド',items:['1','2','3','4','5']}})`,ctx);
assert.equal(vm.runInContext('getTopicDraft().title',ctx),'今日食べたいもの');

vm.runInContext(`onPacket({type:'example',game:'tier',matchNo:7,source:'built-in',
 archiveCount:0,config:{title:'例題',items:['A','B','C','D','E']}})`,ctx);
assert(vm.runInContext('getTopicDraft().archiveNotice',ctx).includes('お題帳がまだ空'));
assert.equal(vm.runInContext('getTopicDraft().archiveId',ctx),null);
assert.equal(painted,2);

// Strictly reserve this special mode for the existing authoring lobby and
// retain the two old options unchanged.
assert(s.includes("setTierMode('self')"));
assert(s.includes("setTierMode('shuffle')"));
assert(s.includes("setTierMode('archive')"));
assert(s.includes("if(room.tierMode==='archive'&&!mine)"));
assert(s.includes("archiveAutoRequested=key"));
console.log('PASS: archive random draw, redraw exclusion, editing and new-round reset');
