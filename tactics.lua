-- Tactics v1. Pure numerical circuits can rank existing legal plans only.
local function readCircuit()
 local v=C.EvolutionTrial
 S.circuit=nil
 if not v then
  local f=io.open(S.circuitPath,"r")
  if not f then return end
  v={}
  for i=1,65 do local x=f:read("*n");if not x then break end;v[i]=x end
  f:close()
 end
 if #v==0 or #v>64 or #v%4~=0 then return end
 for i=1,#v,4 do
  local top=18+(i-1)/4
  for j=i,i+3 do if type(v[j])~="number" or v[j]~=floor(v[j]) then return end end
  if v[i]<1 or v[i]>6 or v[i+1]<1 or v[i+1]>top or v[i+2]<1 or v[i+2]>top or abs(v[i+3])>200 then return end
 end
 S.circuit=v
end
local function circuitValue(o,risk0,gain,t,follow,low,rate)
 local v=S.circuit
 if not v then return 0 end
 local x={1,risk0,1-S.hp/max(1,S.maxhp),1-S.ohp/max(1,S.omhp),
  o.kind=="fight" and 1 or 0,o.kind=="run" and 1 or 0,o.kind=="rest" and 1 or 0,
  o.guard and 1 or 0,o.avoid and 1 or 0,o.mental and 1 or 0,
  min(1,follow/3),min(1,#S.att/3),min(1,t/20),max(0,min(1,low/max(1,S.maxhp))),
  min(1,gain/max(1,rate*t*3)),o.m and min(1,o.m.g/14) or 0,
  min(1,S.sp/150),o.free and 1 or 0}
 local score=0
 for i=1,#v,4 do
  local op,a,b=v[i],x[v[i+1]],x[v[i+2]]
  local y
  if op==1 then y=a*b elseif op==2 then y=a-b elseif op==3 then y=max(a,b)
  elseif op==4 then y=min(a,b) elseif op==5 then y=(a>b and 1 or 0) else y=a*(1-b) end
  y=max(-1,min(1,y))
  x[#x+1]=y
  score=score+y*v[i+3]/100
 end
 return rate*min(30,max(-30,score*12))
end
