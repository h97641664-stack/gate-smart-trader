const BASE="https://open.aicoin.com/api";
const H={"Access-Control-Allow-Origin":"*","Access-Control-Allow-Methods":"GET, OPTIONS","Cache-Control":"no-store","Content-Type":"application/json; charset=utf-8"};
const json=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:H});
async function sign(secret,text){
 const key=await crypto.subtle.importKey("raw",new TextEncoder().encode(secret),{name:"HMAC",hash:"SHA-1"},false,["sign"]);
 const sig=new Uint8Array(await crypto.subtle.sign("HMAC",key,new TextEncoder().encode(text)));
 const hex=Array.from(sig,b=>b.toString(16).padStart(2,"0")).join("");
 return btoa(hex);
}
async function requestAicoin(path,params,env){
 const id=env.AICOIN_ACCESS_KEY_ID,secret=env.AICOIN_ACCESS_SECRET;
 if(!id||!secret)throw Object.assign(new Error("缺少 Cloudflare 服务端密钥"),{status:503,code:"AICOIN_KEYS_MISSING"});
 const nonce=Array.from(crypto.getRandomValues(new Uint8Array(8)),b=>b.toString(16).padStart(2,"0")).join("");
 const timestamp=String(Math.floor(Date.now()/1000));
 const signature=await sign(secret,"AccessKeyId="+id+"&SignatureNonce="+nonce+"&Timestamp="+timestamp);
 const q=new URLSearchParams({...params,AccessKeyId:id,SignatureNonce:nonce,Timestamp:timestamp,Signature:signature});
 const resp=await fetch(BASE+path+"?"+q.toString(),{headers:{Accept:"application/json"},signal:AbortSignal.timeout(10000)});
 const body=await resp.json().catch(()=>({success:false,error:"AiCoin 返回非 JSON 数据"}));
 if(!resp.ok)throw Object.assign(new Error("AiCoin HTTP "+resp.status),{status:resp.status,detail:body});
 if(body.success===false)throw Object.assign(new Error(body.error||("AiCoin error "+body.errorCode)),{status:body.errorCode===401?401:502,detail:body});
 return body;
}
export async function onRequest({request,env}){
 if(request.method==="OPTIONS")return new Response(null,{headers:H});
 if(request.method!=="GET")return json({error:"Method not allowed"},405);
 const u=new URL(request.url),type=u.searchParams.get("type");
 try{
  if(type==="status")return json({configured:!!(env.AICOIN_ACCESS_KEY_ID&&env.AICOIN_ACCESS_SECRET),plan:"free",available:["coins","ticker","candles"],unavailable:{longShort:"basic+",bigOrders:"standard+",liquidations:"advanced+"}});
  if(type==="coins")return json(await requestAicoin("/v2/coin",{},env));
  if(type==="ticker"){
   const list=u.searchParams.get("coin_list")||"bitcoin,ethereum";
   if(!/^[a-z0-9_,]{1,200}$/i.test(list))return json({error:"invalid coin_list"},400);
   return json(await requestAicoin("/v2/coin/ticker",{coin_list:list},env));
  }
  if(type==="candles"){
   const symbol=u.searchParams.get("symbol")||"btcusdt:binance",period=u.searchParams.get("period")||"900",size=u.searchParams.get("size")||"240",since=u.searchParams.get("since");
   if(!/^[a-z0-9_]+:[a-z0-9_]+$/i.test(symbol)||!["300","900","1800","3600","14400","86400"].includes(period)||!/^([1-9]|[1-9][0-9]|[1-4][0-9]{2}|500)$/.test(size)||(since!==null&&!/^\d{1,12}$/.test(since)))return json({error:"invalid candle params"},400);
   const params={symbol,period,size};if(since!==null)params.since=since;
   return json(await requestAicoin("/v2/commonKline/dataRecords",params,env));
  }
  return json({error:"unknown type"},400);
 }catch(e){return json({error:e.message||"AiCoin request failed",code:e.code||"AICOIN_ERROR",detail:e.detail||null},e.status||502)}
}
