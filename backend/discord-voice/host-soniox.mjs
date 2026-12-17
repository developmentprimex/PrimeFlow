const ENDPOINT='wss://stt-rt.soniox.com/transcribe-websocket';
const TERMS=['Mira','PrimeFlow','PrimEx','PX Notes','Mendex'];

export function connectSoniox({WebSocketImpl,key,onTurn,onFailure}){
  const socket=new WebSocketImpl(ENDPOINT,['soniox-api-key',key]);
  let tokens=[],closed=false;
  function close(){
    if(closed)return;
    closed=true;
    socket.close();
  }
  function fail(code){
    if(closed)return;
    close();
    onFailure(code);
  }
  socket.onopen=()=>{
    if(closed)return;
    socket.send(JSON.stringify({model:'stt-rt-v6',audio_format:'pcm_s16le',sample_rate:24000,num_channels:1,
      language_hints:['sq','en','de'],enable_endpoint_detection:true,context:{terms:TERMS}}));
  };
  socket.onmessage=event=>{
    if(closed)return;
    let message;
    try{message=JSON.parse(event.data);}catch{fail('invalid_message');return;}
    if(!message||typeof message!=='object'){fail('invalid_message');return;}
    if(message.error_code||message.error_type){fail(message.error_type??message.error_code);return;}
    for(const token of message.tokens??[]){
      if(token.is_final!==true)continue;
      if(token.text==='<end>'){
        const timed=tokens.filter(t=>Number.isFinite(t.start_ms)&&Number.isFinite(t.end_ms));
        const text=tokens.map(t=>t.text).join('').trim();
        tokens=[];
        if(text&&timed.length)onTurn({text,start:timed[0].start_ms,end:timed.at(-1).end_ms});
      }else if(typeof token.text==='string'&&token.text!=='<fin>')tokens.push(token);
    }
    if(message.finished)fail('stream_finished');
  };
  socket.onerror=()=>fail('socket_error');
  socket.onclose=()=>fail('socket_closed');
  return {close,send(audio){
    if(closed||socket.readyState!==1)return false;
    if(socket.bufferedAmount>96000){fail('audio_backlog');return false;}
    socket.send(Buffer.from(audio.buffer,audio.byteOffset,audio.byteLength));
    return true;
  }};
}
