// Minimal Discord gateway for Mira Host: identifies the second bot and relays
// only what @discordjs/voice needs (voice state/server updates). It never reads
// messages; the existing PrimeFlow bot sends every text message.
const GATEWAY='wss://gateway.discord.gg/?v=10&encoding=json';
const INTENTS=(1<<0)|(1<<7); // GUILDS | GUILD_VOICE_STATES
const RECONNECT_MS=15000;

export function createGateway({token,onDispatch,onReady,onClose,onDiagnostic,WebSocketImpl=globalThis.WebSocket,setTimer=setTimeout,clearTimer=clearTimeout,now=()=>performance.now()}){
  let socket,sequence=null,heartbeat,acked=true,closed=false,userId=null,reconnects=0;
  let sessionId,resumeUrl,reconnectTimer,reconnectDeadline,disconnectedAt;
  const send=payload=>{if(socket?.readyState===1)socket.send(JSON.stringify(payload));};
  function close(){
    closed=true;
    clearTimer(heartbeat);clearTimer(reconnectTimer);clearTimer(reconnectDeadline);
    if(socket?.readyState<2)socket.close(1000,'bye');
  }
  function recovered(outcome){
    if(disconnectedAt==null)return;
    onDiagnostic?.({stage:'gateway_reconnect',outcome,elapsed_ms:Math.round(now()-disconnectedAt)});
    clearTimer(reconnectDeadline);disconnectedAt=null;reconnects=0;
  }
  function beat(interval,first){
    heartbeat=setTimer(()=>{
      if(closed)return;
      if(!acked){socket?.close(4000,'zombie');return;}
      acked=false;send({op:1,d:sequence});beat(interval,false);
    },first?Math.floor(interval*Math.random()):interval);
  }
  function connect(){
    socket=new WebSocketImpl(resumeUrl??GATEWAY);
    socket.onmessage=event=>{
      let message;try{message=JSON.parse(typeof event.data==='string'?event.data:Buffer.from(event.data).toString());}catch{return;}
      if(message.s!=null)sequence=message.s;
      if(message.op===10){
        acked=true;beat(message.d.heartbeat_interval,true);
        if(sessionId)send({op:6,d:{token,session_id:sessionId,seq:sequence}});
        else send({op:2,d:{token,intents:INTENTS,properties:{os:process.platform,browser:'primeflow-mira-host',device:'primeflow-mira-host'}}});
      }else if(message.op===11)acked=true;
      else if(message.op===1)send({op:1,d:sequence});
      else if(message.op===7||message.op===9){
        onDiagnostic?.({stage:'gateway_signal',opcode:message.op,resumable:message.op===9?message.d===true:null});
        if(message.op===9&&message.d!==true){sessionId=null;sequence=null;resumeUrl=null;}
        socket.close(4001,'reconnect');
      }
      else if(message.op===0){
        if(message.t==='READY'){
          userId=message.d.user.id;sessionId=message.d.session_id;
          if(message.d.resume_gateway_url){
            const url=new URL(message.d.resume_gateway_url);
            url.search=new URL(GATEWAY).search;resumeUrl=url.href;
          }
          recovered('ready');onReady?.(userId);
        }
        if(message.t==='RESUMED')recovered('resumed');
        onDispatch?.(message.t,message.d);
      }
    };
    socket.onclose=event=>{
      clearTimer(heartbeat);
      if(closed)return;
      const code=event?.code??0;
      onDiagnostic?.({stage:'gateway_disconnect',close_code:code});
      if([4004,4010,4011,4012,4013,4014].includes(code)){close();onClose?.(code);return;}
      if([1000,1001,4007,4009].includes(code)){sessionId=null;sequence=null;resumeUrl=null;}
      if(disconnectedAt==null){
        disconnectedAt=now();
        reconnectDeadline=setTimer(()=>{
          recovered('timeout');close();onClose?.(code);
        },RECONNECT_MS);
      }
      reconnectTimer=setTimer(connect,1000*++reconnects);
    };
    socket.onerror=()=>onDiagnostic?.({stage:'gateway_transport_error'});
  }
  connect();
  return {
    get userId(){return userId;},
    // Only voice state updates (op 4) from @discordjs/voice are relayed.
    raw(payload){if(payload?.op===4)send({op:4,d:payload.d});},
    close,
  };
}
