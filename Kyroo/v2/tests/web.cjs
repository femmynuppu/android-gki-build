const { chromium }=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const url=require('node:url').pathToFileURL(path.resolve(__dirname,'../module/webroot/index.html')).href;
const shots=process.env.SHOTS;
function mock(){
    window.calls=[];window.deny=false;window.maxPending=0;
    let pending=0,n=0;
    const slots=[];
    const config={limits:'0,0,0,0',rules:'',sleep:0,profile:'stock',hz:'stock',touch:0,guard:0,bbr:1,size:8,algo:'auto',managed:0};
    const options={care:0,language:'id',heat:0,bootHeat:0,canSeparate:true,heatLevel:2,sleepProfile:'battery',singlePage:0,pageCluster:3,zramOnly:true,powerAidl:true,route:true};
    const state={config,options,previous:null,blocked:false,conflicts:'',problem:false,
        perf:{hz:[60,90,120,144],cpu:true,gpu:true,touch:false,touchLabel:'Driver tidak menyediakan kontrol laju sentuh.',guard:true},
        mem:{algos:['lz4','lz4k','lz4kd','zstd'],preferred:'lz4k',little:'0,1,2,3',bbr:true,tcp:'bbr',activeAlgo:'zstd',activeKiB:0,diskKiB:25165824}};
    window.state=state;
    window.ksu={exec(command,opts,cb){
        if(!command.startsWith('/data/adb/ksu/bin/busybox sh /data/adb/modules/kyroo_13t/kyroo.sh ')||opts!=='{}')throw Error('Unexpected command');
        const [op,...args]=command.split(' ').slice(3);
        window.calls.push([op,...args]);window.maxPending=Math.max(++pending,window.maxPending);
        let reply=state;
        if(op==='sample'||op==='panel'){
            n++;
            const cpu=Array.from({length:8},(_,i)=>[(i+1)*10*n,100*n,450000+i*250000]);
            reply={severity:3,halReady:true,skinSeverity:0,skinC:42.4,zonesEnabled:53,zonesKnown:54,displayManagerHz:120,surfaceHz:window.hot?60:120,alert:'idle',routing:'waiting',mode:config.profile,caps:[1200000,null,null,219000000],targetHz:config.hz,thermalHz:window.hot?60:null,miuiHz:120,data:{chargeType:'USB_PD',fastCharge:false,inputSuspended:false,chargeControlEndThreshold:null,psiSomeAvg10:2.3,psiFullAvg10:0,capacity:84,microamps:-110000,microvolts:4310000,cycles:201,soh:93,fullUAh:4517000,designUAh:4900000,cpu,time:Date.now(),hz:null,gpu:0,gpuKHz:385000,touchHz:240,temp:window.testTemp===undefined?34.8:window.testTemp,cpuTemp:46.2,gpuTemp:43.4,temps:[['cpu',46.2],['<img src="x">',30]],ramTotal:8388608,ramAvail:4194304,zramTotal:0,zramUsed:0,zramPhys:4,zramAlgo:'zstd',charging:true,brightness:null},reason:'none',pressure:'normal',displayHz:op==='panel'?(window.hot?60:120):null};
        }
        if(op==='panel'&&window.cool)reply.severity=1;
        if(op==='panel')reply.statusOverride=window.forced??null;
        if(op==='panel'&&window.noHal)Object.assign(reply,{severity:null,halReady:null,skinSeverity:null,skinC:null,zonesEnabled:null,zonesKnown:null,thermalHz:null,miuiHz:null,surfaceHz:null,displayManagerHz:null});
        if(op==='clocks')reply=[{steps:[450000,1400000,2000000],max:1400000},null,null,{steps:[219000000,538000000],max:538000000}];
        if(op==='profiles')reply=slots.filter(Boolean);
        if(op==='heat'&&!window.deny){
            const [key,val]=args;
            if(key==='level'){
                options.heatLevel=+val;
                if(options.heat)options.heat=+val;
                if(options.bootHeat)options.bootHeat=+val;
            }else if(key==='boot')options.bootHeat=+val?options.heatLevel:0;
            else options.heat=+val?options.heatLevel:0;
            reply={heat:options.heat,bootHeat:options.bootHeat,heatLevel:options.heatLevel,canSeparate:options.canSeparate};
        }
        if(op==='options'){
            Object.assign(options,{care:+args[0],language:args[1],sleepProfile:args[2],heat:args[3]==="keep"?options.heat:+args[3],singlePage:+args[4],pageCluster:+args[4]?0:3});
        }
        if(op==='modes'||op==='game')reply={current:args[1]||'standard',available:'standard,custom'};
        if(op==='generate')reply={cpu:[{cpus:'0-3',ceilingKHz:1400000},{cpus:'4-6',ceilingKHz:2800000},{cpus:'7',ceilingKHz:2800000}],
            gpu:[{ceilingHz:538000000}],ram:{totalKiB:11728120,zramGiB:8},
            customLimits:{compatible:true,limits:{balanced:'1200000,2200000,2200000,450000000',battery:'950000,1800000,1800000,368000000',eco:'750000,1200000,1200000,292000000'}}};
        if(op==='delete'){if(slots[+args[0]-1]?.time===+args[1])delete slots[+args[0]-1];reply=slots.filter(Boolean);}
        if(op==='profiles'&&window.auto)reply.push({slot:7,time:1797207891,config:{...config}});
        if(op==='save'){
            const slot=Number(args[0]);
            slots[slot-1]={slot,time:1797207826,config:{...config}};reply=slots;
        }
        if(op==='restore'){
            const {size,algo,managed}=config;
            state.previous={...config};
            Object.assign(config,slots[+args[0]-1].config,{size,algo,managed});
        }
        if(op==='packages') reply=['com.example.arcade'];
        if(op==='apply'&&!window.deny){
            state.previous={...config};config.rules=args[8]==='-'?'':args[8];config.sleep=Number(args[9]);config.limits=args[10]||"0,0,0,0";
            [config.profile,config.hz]=args;config.touch=+args[2];config.guard=+args[3];config.bbr=+args[6];
            if(args[4]!=='0'||args[5]!=='0'||args[7]!=='-')throw Error('Retired field sent');
        }
        if(op==='toggle'&&!window.deny){
            const [key,val]=args;
            state.previous={...config};config[key]=+val;
            reply={config,previous:state.previous,tcp:config.bbr?'bbr':'cubic'};
        }
        if(op==='memory'){config.size=+args[0];config.algo=args[1];config.managed=1;}
        setTimeout(()=>{
            pending--;
            const error=window.deny&&['apply','toggle','heat'].includes(op);
            window[cb](error?1:0,JSON.stringify(reply),error?'Profil ditolak':'');
        },['toggle','heat'].includes(op)&&window.delay?window.delay:25);
    }};
}
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM||undefined});
 try{
    const page=await browser.newPage({viewport:{width:390,height:844},locale:'id-ID',colorScheme:'light'});
    page.setDefaultTimeout(4000);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('console',m=>{if(m.type()==='error')errors.push(m.text());});
    const read=id=>page.textContent('#'+id);
    const click=id=>page.click('#'+id);
    const shot=async name=>{if(shots)await page.screenshot({path:path.join(shots,'kyroo-v2-'+name+'.png')});};
    await page.goto(url);
    assert.equal(await read('headline'),'Buka dari KernelSU');
    assert.equal(await read('temp'),'–');
    assert(await page.isDisabled('#profile'));
    await page.addInitScript(mock);
    await page.reload();
    await page.waitForFunction(()=>document.querySelector('#hz').textContent==='120 Hz');
    assert.equal(await read('ram'),'4,00 GiB / 8,00 GiB');assert.equal(await read('zramTop'),'Tidak aktif');assert(await page.isDisabled('#touch'));
    await shot('pengaturan');
    await click('en');
    assert.equal(await read('prefs'),'Settings');
    await click('memory');assert.equal(await read('title'),'Set up ZRAM');await click('close');
    await page.reload();await page.waitForFunction(()=>document.querySelector('#hz').textContent==='120 Hz');
    assert.equal(await read('prefs'),'Settings');
    assert.match(await read('bbrCopy'),/outgoing TCP/);
    assert.match(await read('guardCopy'),/10%/);
    await click('bbrDetail');assert.equal(await read('hint'),'Bottleneck Bandwidth and Round-Trip Time');
    assert.match(await read('content'),/UDP/);await click('close');
    await click('id');assert.equal(await read('prefs'),'Pengaturan');
    assert.match(await read('bbrCopy'),/laju kirim/);
    assert.match(await read('tcpHelp'),/TCP aktif · BBR/);
    await click('guardDetail');assert.match(await read('content'),/MemAvailable/);
    assert.match(await read('content'),/PSI/);await click('close');
    assert(!(await page.locator('body').innerText()).includes('zRAM'));
    await click('live');
    await page.waitForFunction(()=>document.querySelector('#cores div span:nth-child(3)')?.textContent==='90%');
    assert.equal(await read('zram'),'Tidak aktif');assert.equal(await read('phys'),'4 KiB');assert.equal(await read('gpu'),'0%');
    assert.equal(await read('brightness'),'–');assert.equal(await read('touchHz'),'240 Hz');
    assert.equal(await read('capacity'),'84%');
    assert.equal(await read('soh'),'93%');assert.equal(await read('watts'),'0,47 W');
    assert.equal(await read('full'),'4517 mAh');assert.equal(await read('design'),'4900 mAh');
    assert.equal(await read('current'),'-110 mA');assert.equal(await read('volts'),'4,31 V');
    await click('en');assert.equal(await read('volts'),'4.31 V');assert.equal(await read('active'),'System');
    await click('id');
    await click('theme');await shot('monitor');
    await page.click('summary');
    await page.waitForSelector('#zones dt');
    assert.equal(await page.locator('#zones img').count(),0);
    await click('prefs');await click('theme');
    const writes=()=>page.evaluate(()=>calls.filter(([op])=>!['sample','panel','status','packages'].includes(op)));
    await click('memory');
    await page.selectOption('select:first-of-type >> nth=0','24');
    await click('confirm');
    assert((await read('hint')).includes('8 GiB'));
    await shot('zram');
    await click('close');assert.equal((await writes()).length,0);
    await click('memory');await page.locator('select').first().selectOption('12');await click('confirm');await click('confirm');
    await page.waitForFunction(()=>document.querySelector('#memory b').textContent==='12 GiB');
    assert.deepEqual((await writes())[0],['memory','12','auto']);
    const settled=()=>page.waitForSelector('#settings[aria-busy="false"]');
    await settled();
    assert.equal(await page.locator('#save, .actions').count(),0);
    await click('rate');assert.equal(await page.locator('input[type=radio]').count(),5);
    assert.equal(await read('confirm'),'Terapkan');
    await page.check('input[value="144"]');await click('close');assert.equal((await writes()).length,1);
    await click('en');await click('rate');assert.equal(await read('confirm'),'Apply');
    await page.check('input[value="144"]');await click('confirm');await settled();
    assert.equal((await writes()).length,2);assert.equal((await writes()).at(-1)[2],'144');
    await click('id');
    await click('profile');await page.check('input[value=battery]');await click('confirm');await settled();
    assert.equal((await writes()).at(-1)[1],'battery');
    await click('undo');await click('confirm');await settled();assert.equal(await read('profile b'),'Bawaan');
    await click('undo');await click('confirm');await settled();assert.equal(await read('profile b'),'Hemat');
    await page.evaluate(()=>window.deny=true);
    await click('guard');await page.waitForFunction(()=>document.querySelector('#message').textContent==='Profil ditolak');
    await settled();assert(!(await page.isChecked('#guard')));await page.evaluate(()=>window.deny=false);
    for(const id of ['guard','bbr','sleep']){
        const initial=await page.isChecked('#'+id);
        for(const state of [!initial,initial]){
            const count=(await writes()).length;
            await click(id);await settled();
            assert.equal((await writes()).length,count+1,id);
            assert.deepEqual((await writes()).at(-1),['toggle',id,String(+state)]);
            assert.equal(await page.isChecked('#'+id),state);
        }
    }
    await click('sleep');await settled();await click('en');
    await page.evaluate(()=>window.hot=true);
    assert(await page.isChecked('#sleep'));
    await click('perApp');await click('confirm');
    await page.fill('#packageName','invalid');await click('confirm');
    assert.equal(await read('invalid'),'Enter a valid package name. Each app can have only one profile.');
    await click('loadApps');await page.selectOption('#installed','com.example.arcade');
    await page.locator('select').nth(1).selectOption('performance');
    await page.locator('select').nth(2).selectOption('120');
    await click('confirm');await settled();
    assert.deepEqual((await writes()).at(-1).slice(-2),['com.example.arcade:performance:120','1']);
    await page.waitForFunction(()=>document.querySelector('#rateNotice').textContent.includes('60 Hz due to heat'));
    assert.equal(await read('hz'),'60 Hz');
    await click('id');assert((await read('rateNotice')).includes('karena suhu'));
    await click('en');await click('perApp');await page.click('.rule');await click('removeRule');
    assert.equal(await read('perApp b'),'Set up');
    await settled();await click('id');
    for(const width of [320,360,390,412,768]){
        await page.setViewportSize({width,height:800});
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Overflow '+width);
    }
    await page.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'));});
    const count=await page.evaluate(()=>calls.length);await page.waitForTimeout(1250);
    assert.equal(await page.evaluate(()=>calls.length),count);
    assert.equal(await page.evaluate(()=>maxPending),1);
    await page.evaluate(()=>{window.hot=false;state.perf.touch=true;state.blocked=true;state.conflicts='femii-kernel-optimizer';Object.defineProperty(document,'hidden',{value:false});document.dispatchEvent(new Event('visibilitychange'));});
    await page.waitForFunction(()=>document.querySelector('#hz').textContent==='120 Hz');
    await page.waitForSelector('#conflict');
    assert(await page.isDisabled('#profile'));
    assert((await read('conflict')).includes('femii-kernel-optimizer'));

    await page.evaluate(()=>{state.blocked=false;state.conflicts='';document.dispatchEvent(new Event('visibilitychange'));});
    await page.waitForFunction(()=>!document.querySelector('#touch').disabled);
    await click('touch');await settled();
    assert.deepEqual((await writes()).at(-1),['toggle','touch','1']);
    await click('touch');await settled();assert.deepEqual((await writes()).at(-1),['toggle','touch','0']);
    assert(await page.isChecked('#sleep'));
    await page.evaluate(()=>window.delay=300);
    await page.evaluate(()=>{
        for(const id of ['guard','sleep','guard','guard','guard'])document.getElementById(id).click();
    });
    assert.equal(await page.isDisabled('#sleep'),false);
    assert(!(await page.isChecked('#sleep')));assert(!(await page.isChecked('#guard')));
    await settled();
    assert.deepEqual(await page.evaluate(()=>[state.config.guard,state.config.sleep,maxPending]),[0,0,1]);
    for(const width of [320,345,360,383,384,390,412,465,530,768,1024]){
        await page.setViewportSize({width,height:800});
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Memory overflow '+width);
    }
    await page.evaluate(()=>window.delay=0);
    await click('tune');await page.waitForSelector('#domain0');
    assert(await page.isDisabled('#domain1'));
    assert.equal(await page.locator('#domain0 option[value="2000000"]').count(),0);
    await click('confirm');assert.match(await read('invalid'),/setidaknya/);
    await page.selectOption('#domain0','1400000');await page.selectOption('#domain3','219000000');
    await click('confirm');await settled();
    assert.equal((await writes()).at(-1).at(-1),'1400000,0,0,219000000');
    assert.equal(await read('profile b'),'Kustom');
    await page.waitForSelector('#capNotice');
    assert.match(await read('capNotice'),/1200 MHz, target 1400 MHz/);
    await click('perApp');await click('confirm');
    await page.fill('#packageName','com.example.game');await page.selectOption('#ruleTouch','game');
    await click('confirm');await settled();
    assert.equal((await writes()).at(-1)[9],'com.example.game:custom:inherit:game');
    await click('library');await page.click('.slot button:nth-child(2)');
    await page.waitForSelector('.slot small');await click('close');
    await click('profile');await page.check('input[value=eco]');await click('confirm');await settled();
    assert.equal(await read('profile b'),'Hemat+');
    await click('library');await page.click('.slot button:first-child');await click('close');
    assert.equal(await read('profile b'),'Hemat+');
    await click('library');await page.click('.slot button:first-child');await click('confirm');await settled();
    assert.deepEqual((await writes()).at(-1),['restore','1','1797207826']);
    assert.equal(await read('profile b'),'Kustom');
    await click('library');await page.click('.delete');await click('close');
    assert.equal((await writes()).at(-1)[0],'profiles');
    await click('library');await page.click('.delete');await click('confirm');
    await page.waitForSelector('.slot');assert.equal(await page.locator('.delete').count(),0);
    assert.deepEqual((await writes()).at(-1),['delete','1','1797207826']);await click('close');
    await page.evaluate(()=>window.auto=true);
    await click('library');await page.waitForSelector('.slot .delete');assert.equal(await page.locator('.slot').count(),6);
    assert.equal(await page.locator('.slot:last-child button').count(),2);await click('close');
    await click('generate');await page.waitForSelector('#preset');
    await page.selectOption('#preset','eco');assert.match(await read('content'),/292 MHz/);
    await click('confirm');await settled();
    assert.equal((await writes()).at(-1).at(-1),'750000,1200000,1200000,292000000');
    await click('perApp');await page.click('.rule');await page.selectOption('#ruleRender','render');
    await click('confirm');await settled();
    assert.match((await writes()).at(-1)[9],/:both$/);
    for(const [key,val] of [['care','80'],['sleepProfile','eco'],['pageMode','1']]){
        await click(key);
        if(key==='care')assert.equal(await page.locator('#optionValue option').count(),17);
        await page.selectOption('#optionValue',val);await click('confirm');await settled();
        assert.equal((await writes()).at(-1)[0],'options');
    }
    assert.deepEqual((await writes()).at(-1),['options','80','id','eco','keep','1']);
    await click('adaptive');
    assert(await page.isHidden('#confirm'));
    assert(!(await page.isChecked('#heatNow')));
    assert(!(await page.isChecked('#heatBoot')));
    await click('heatBoot');await settled();
    assert.deepEqual((await writes()).at(-1),['heat','boot','1']);
    assert(!(await page.isChecked('#heatNow')));
    assert.match(await read('heatSummary'),/Setelah reboot · Sedang/);
    await page.selectOption('#heatLevel','3');await settled();
    assert.deepEqual((await writes()).at(-1),['heat','level','3']);
    await page.evaluate(()=>{window.delay=150;for(const id of ['heatNow','heatBoot','heatNow','heatNow'])document.getElementById(id).click();});
    assert(await page.isChecked('#heatNow'));assert(!(await page.isChecked('#heatBoot')));
    await settled();
    assert.deepEqual(await page.evaluate(()=>[state.options.heat,state.options.bootHeat,maxPending]),[3,0,1]);
    await page.evaluate(()=>{window.delay=0;window.deny=true;});
    await click('heatNow');await settled();
    assert(await page.isChecked('#heatNow'));assert.match(await read('invalid'),/ditolak/);
    await page.evaluate(()=>{window.deny=false;});await click('close');
    assert.equal(await read('adaptive b'),'Berat');
    assert.match(await read('heatHelp'),/Nonaktif/);
    await click('care');await page.selectOption('#optionValue','81');await click('confirm');await settled();
    assert.deepEqual(await page.evaluate(()=>[state.options.heat,state.options.bootHeat]),[3,0]);
    await click('adaptive');await click('heatNow');await click('close');await settled();
    assert.equal(await read('adaptive b'),'Nonaktif');
    await page.waitForSelector('#careNotice');
    await click('gameModes');await page.selectOption('#gamePackage','com.example.arcade');
    await page.waitForSelector('#gameResult select');
    assert.equal(await page.locator('#gameResult select option').count(),2);
    await page.selectOption('#gameResult select','custom');await click('confirm');
    await page.waitForFunction(()=>!document.querySelector('dialog').open);
    assert.deepEqual((await writes()).at(-1),['game','com.example.arcade','custom']);
    await click('en');await click('adaptive');
    assert.match(await read('heatSummary'),/After restart · Off/);await click('close');await click('live');
    assert.equal(await read('powerHal'),'Detected');assert.equal(await read('severity'),'Severe · 3');
    assert.equal(await read('chargeType'),'USB PD');assert.equal(await read('fastCharge'),'No');
    assert.equal(await read('endThreshold'),'–');assert.equal(await read('psiSome'),'2.30%');assert.equal(await read('psiFull'),'0.00%');
    await click('prefs');
    for(const width of [320,390,412]){
        await page.setViewportSize({width,height:800});
        for(const id of ['care','adaptive','generate','library','gameModes']){
            await click(id);
            if(id==='generate')await page.waitForSelector('#preset');
            if(id==='gameModes')await page.waitForSelector('#gamePackage');
            if(id==='library')await page.waitForSelector('.slot');
            assert(await page.evaluate(()=>{const d=document.querySelector('dialog');return d.scrollWidth<=d.clientWidth+1}),id+' '+width);
            await click('close');
        }
    }
    await click('id');
    assert.equal(await page.textContent('h1'),'KYRO');
    assert.equal(await read('ramPercent'),'50%');
    assert.equal(await page.getAttribute('#ramBar','stroke-dashoffset'),'50');
    assert.equal(await page.getAttribute('#zramBar','visibility'),'hidden');
    assert.equal(await page.locator('#diagnosis,#protect,#charge,#apps,#saver,#rules,#releaseSaver').count(),0);
    for(const lang of ['en','id']){
        await click(lang);
        assert.doesNotMatch(await page.innerText('#settings'),/Suhu dan daya|Heat and power|Hemat otomatis|Automatic battery saver/i);
    }
    await page.evaluate(()=>{window.hot=true;document.dispatchEvent(new Event('visibilitychange'));});
    await page.waitForFunction(()=>document.querySelector('#hz').textContent==='60 Hz');
    await click('live');
    assert.equal(await read('halReady'),'Siap');assert.equal(await read('skinC'),'42,4 °C');
    assert.equal(await read('skinSeverity'),'Normal · 0');
    assert.equal(await read('zoneCount'),'53 / 54');
    assert.equal(await read('dmHz'),'120 Hz');assert.equal(await read('sfHz'),'60 Hz');
    assert.equal(await read('thermalHz'),'60 Hz');assert.equal(await read('miuiLimit'),'120 Hz');
    assert.match(await read('thermalNote'),/berbeda/);
    await click('en');assert.equal(await read('halReady'),'Ready');
    await page.evaluate(()=>{window.forced=true;document.dispatchEvent(new Event('visibilitychange'));});
    await page.waitForFunction(()=>document.querySelector('#overrideStatus').textContent==='Yes');
    assert.match(await read('thermalNote'),/overridden/);
    await page.evaluate(()=>{window.forced=null;window.noHal=true;document.dispatchEvent(new Event('visibilitychange'));});
    await page.waitForFunction(()=>document.querySelector('#halReady').textContent==='–');
    for(const key of ['overrideStatus','skinC','skinSeverity','severity','zoneCount','dmHz','sfHz','miuiLimit','thermalHz'])assert.equal(await read(key),'–',key);
    assert.match(await read('thermalNote'),/missing/);
    assert.equal(await page.locator('body').innerText().then(v=>/Kyroo?\b/.test(v)),false);
    await click('prefs');
    for (const [width,height] of [[320,720],[390,844],[880,390]]){
        await page.setViewportSize({width,height});
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    }
    await page.setViewportSize({width:390,height:844});
    await page.emulateMedia({reducedMotion:'reduce'});
    await click('id');
    const colors=async temp=>{
        await page.evaluate(value=>{window.testTemp=value;document.dispatchEvent(new Event('visibilitychange'));},temp);
        await page.waitForFunction(v=>document.querySelector('#temp').textContent===(v===null?'–':v.toFixed(1).replace('.',',')+' °C')&&!document.querySelector('#memoryTop').hidden,temp);
        return page.evaluate(()=>{
            const c=selector=>getComputedStyle(document.querySelector(selector));
            return [c('#temp').color,c('#batteryTemp svg').color,c('.hero').backgroundColor,c('#hz').color];
        });
    };
    const luma=rgb=>rgb.match(/\d+/g).map(n=>+n/255).reduce((sum,x,i)=>sum+[0.2126,0.7152,0.0722][i]*(x<=.04045?x/12.92:((x+.055)/1.055)**2.4),0);
    for(const theme of ['light','dark']){
        const seen=new Map();
        for(const val of [0,12,20,30,34,36,38,40,41,43,49,52,65,80,-5,84,null]){
            const [fg,icon,bg,other]=await colors(val);
            assert.equal(fg,icon);
            assert.notEqual(fg,other);
            const a=luma(fg),b=luma(bg);
            assert((Math.max(a,b)+.05)/(Math.min(a,b)+.05)>=4.5,theme+' '+val+' '+fg);
            seen.set(val,fg);
        }
        assert.equal(seen.get(-5),seen.get(0));assert.equal(seen.get(84),seen.get(80));
        assert.equal(new Set(seen.values()).size,seen.size-2);
        assert.match(seen.get(null),/^rgb/);
        await click('theme');
    }
    assert.deepEqual(errors,[]);
    console.log('WebUI PASS: heat scheduling, override, rapid switch queue, branding, thermal, HAL missing, gauge, retired charging rules, battery temperature colors, generator, swap, battery reminders, render, Android Game Mode, PSI, thermal, delete, BMS, custom profiles, backups, touch rules, BBR/Guard help, auto-apply, rollback, display caps, localization, offline, live samples, CPU deltas, zero/null, DOM, 12/24 warning, cancel, error, apply, visibility, single flight, widths 320–1024');
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
