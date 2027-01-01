const BASE="https://api.gateio.ws/api/v4/futures/usdt";
const H={"Access-Control-Allow-Origin":"*","Access-Control-Allow-Methods":"GET, OPTIONS","Cache-Control":"public, max-age=5","Content-Type":"application/json; charset=utf-8"};
export async function onRequest({request}) {
 if(request.method==="OPTIONS") return new Response(null,{headers:H});
 if(request.method!=="GET") return new Response("Method not allowed",{status:405,headers:H});
 const u=new URL(request.url),type=u.searchParams.get("type");let path;
 if(type==="tickers") path="/tickers";
 else if(type==="contracts") path="/contracts";
 else if(type==="candles"){
  const contract=u.searchParams.get("contract")||"BTC_USDT", interval=u.searchParams.get("interval")||"15m";
  if(!/^[A-Z0-9_]{3,30}$/.test(contract)||!["5m","15m","1h","4h","1d"].includes(interval))return new Response(JSON.stringify({error:"bad params"}),{status:400,headers:H});
  const limit=Math.max(30,Math.min(240,Number(u.searchParams.get("limit")||240))),to=u.searchParams.get("to");
  if(to!==null&&!/^\\d{1,12}$/.test(to))return new Response(JSON.stringify({error:"bad time cursor"}),{status:400,headers:H});
  path=`/candlesticks?contract=${encodeURIComponent(contract)}&interval=${interval}&limit=${limit}${to!==null?`&to=${to}`:""}`;
 } else return new Response(JSON.stringify({error:"unknown type"}),{status:400,headers:H});
 try{const r=await fetch(BASE+path,{headers:{Accept:"application/json"},cf:{cacheTtl:5,cacheEverything:true}});return new Response(await r.text(),{status:r.status,headers:H})}
 catch(e){return new Response(JSON.stringify({error:"Gate API unavailable"}),{status:502,headers:H})}
}