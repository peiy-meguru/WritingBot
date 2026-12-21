'use strict';
const Machine=(()=>{
  let state,online=false,request=0;
  function display() {
    const real=!!state?.host;
    $('machineStatus').classList.toggle('offline',!online);
    $('machineStatus').textContent=!online?'后端离线':real?`实机 · ${state.transport==='usb'?'USB':'Wi-Fi'}`:'本机 · 模拟机';
    $('machineName').textContent=real?'ESP32-S3':'模拟机 · A4';
    $('backendState').textContent=!online?'检查本机服务':real?`${state.host} · ${state.calibrated?'已校准':'待校准'}`:'后端已连接 · 生成 PNG';
    $('plant').hidden=real;
    $('resumeJob').hidden=!state?.active;
    if(current) {navigation(current);Player.updateButton(current);}
  }
  async function refresh(data) {
    const id=++request;
    try {
      const result=await api('machine',data);
      if(id!==request) return;
      state=result;online=true;
    } catch(error) {
      if(id===request && error instanceof TypeError) online=false;
      throw error;
    } finally {if(id===request) display();}
  }
  function active(id) {
    request++;state={...state,active:id};display();
  }
  async function panel() {
    const scope=openPanel('machine','连接与校准');
    const info=append('p','正在连接本机后端…');
    const error=append('div','');error.setAttribute('role','alert');
    function show(e) {error.textContent=e instanceof TypeError?'本机后端无响应，请重启工作台后重试。':e.message;}
    try {await refresh();}
    catch(e) {if(!scope.aborted) {info.textContent='连接失败';show(e);button('重新连接',panel);}return;}
    if(scope.aborted) return;
    const target=state;
    info.textContent=`后端已连接 · ${location.host}。${target.host?'已选择实机 '+target.host:'当前为模拟机，完成后自动下载 PNG。'}`;
    if(target.active) {
      append('p','作业已锁定设备和校准值。请先结束当前作业。');
      button('返回书写',()=>{closePanel();Player.resume();});return;
    }
    function field(parent,label,id,value,min,max,step=1) {
      const input=append('input','',append('label',label,parent));
      input.id=id;input.value=value;
      if(min!==undefined) Object.assign(input,{type:'number',min,max,step,required:true});
      return input;
    }
    let pending=false;
    function operation(id,title,data,parent) {
      const b=append('button',title,parent);b.id=id;
      b.onclick=async()=>{
        if(pending || scope.aborted) return;
        pending=true;error.textContent='';
        const fields=[...$('contents').querySelectorAll('button:enabled,input:enabled,select:enabled')];
        try {
          const change=data();
          fields.forEach(el=>el.disabled=true);
          await refresh({epoch:target.epoch,...change});
          if(!scope.aborted) panel();
        } catch(e) {
          if(!scope.aborted) {show(e);fields.forEach(el=>el.disabled=false);}
        } finally {pending=false;}
      };
      return b;
    }
    if(!target.host) {
      const tabs=append('div','');tabs.className='pair linkChoice';
      const usb=append('button','USB 有线',tabs),wifi=append('button','Wi-Fi 无线',tabs);
      usb.id='usbMode';wifi.id='wifiMode';
      const cable=append('div',''),radio=append('div','');
      cable.className=radio.className='linkFields';
      append('p','数据线插开发板的原生 USB 口。UART 口用于烧录和日志。',cable);
      const status=append('p','',cable);status.setAttribute('role','status');
      const label=append('label','控制器端口',cable),port=append('select','',label);
      port.id='usbPort';
      const scan=append('button','重新扫描',cable);scan.id='scanUsb';
      const connect=operation('connectUsb','连接 USB',()=>({op:'connect',transport:'usb',port:port.value}),cable);
      port.onchange=()=>connect.disabled=!port.value;
      scan.onclick=async()=>{
        if(scan.disabled || pending) return;
        error.textContent='';
        scan.disabled=true;label.hidden=connect.hidden=true;
        port.replaceChildren();status.textContent='正在查找 USB 设备…';
        try {
          const {ports}=await api('ports',undefined,scope);
          if(scope.aborted) return;
          if(!ports.length) {status.textContent='未发现原生 USB 设备。请检查接口和数据线后重新扫描。';return;}
          if(ports.length>1) port.add(new Option('请选择要连接的端口',''));
          for(const name of ports) port.add(new Option(name,name));
          connect.disabled=!port.value;
          label.hidden=connect.hidden=false;
          status.textContent='连接时会检查固件，不移动笔架。';
        } catch(e) {if(!scope.aborted) status.textContent=e.message;}
        finally {if(!scope.aborted) scan.disabled=false;}
      };
      append('p','电脑连接 InkRail-S3 热点，密码见启动串口。连接测试不会移动笔架。',radio);
      const host=field(radio,'控制器 IPv4','boardHost','192.168.4.1');
      operation('connectBoard','连接 Wi-Fi',()=>({op:'connect',transport:'tcp',host:host.value.trim()}),radio);
      function choose(wired) {
        usb.setAttribute('aria-pressed',wired);wifi.setAttribute('aria-pressed',!wired);
        cable.hidden=!wired;radio.hidden=wired;error.textContent='';
        if(wired) scan.click();
      }
      usb.onclick=()=>choose(true);wifi.onclick=()=>choose(false);choose(true);
    } else {
      operation('disconnectBoard','断开设备，切换到模拟机',()=>({op:'disconnect'}));
      append('h3',target.calibrated?'校准值已确认 · 本次连接有效':'确认行程与反向补偿');
      append('p','初始值来自固件。请按机器的实测值确认。使用校准样张后，量取横、竖两条边，输入实测长度换算。');
      const grid=append('div','');grid.className='pair';
      const steps=['X','Y'].map((axis,i)=>field(grid,axis+' 半步 / 32 mm','steps'+axis,target.scale[i],3900,4250));
      const lash=['X','Y'].map((axis,i)=>field(grid,axis+' 回差 · 半步','lash'+axis,target.scale[i+2],0,64));
      const measure=['X','Y'].map(axis=>field(grid,axis+' 实测 · mm','length'+axis,100,90,110,.01));
      button('按 100 mm 样张换算',()=>{
        if(measure.every(el=>el.reportValidity())) steps.forEach((el,i)=>el.value=Math.round(target.scale[i]*100/Number(measure[i].value)));
      });
      operation('applyScale','确认并检查校准值',()=>{
        const fields=[...steps,...lash];
        if(!fields.every(el=>el.reportValidity())) throw Error('请检查半步数范围。');
        return {op:'calibrate',scale:fields.map(el=>Number(el.value))};
      });
    }
    if(!target.host || target.calibrated) {
      const sample=append('button','打开 100 mm 校准样张');sample.id='testCard';
      sample.onclick=async()=>{
        sample.disabled=true;
        try {
          const data={...defaults,text:'',extras:[{page:1,source:'@框 30 30 100 100'}]};
          const info=await api('preview',data);
          if(scope.aborted) return action(info,'forget');
          closePanel();Player.open({...info,data,state:{status:'waiting'},dots:[],ticket:0,card:true});
        } catch(e) {show(e);sample.disabled=false;}
      };
    }
    button('刷新后端状态',panel);
  }
  function setup() {
    $('connection').onclick=$('machineStatus').onclick=panel;
    $('resumeJob').onclick=()=>Player.resume();
    refresh().catch(errorMessage);
    setInterval(()=>{if(Player.editing && !dialogMode && !document.hidden) refresh().catch(()=>{});},5000);
  }
  return {setup,refresh,active,panel,get state(){return state;},get online(){return online;}};
})();
