function parts(date,zone){
  const formatter=new Intl.DateTimeFormat('en-GB',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
  return formatter.formatToParts(date).reduce((value,part)=>{if(part.type!=='literal')value[part.type]=part.value;return value;},{});
}
export function wallTimeForInstant(value,zone){
  const p=parts(new Date(value),zone);return p.year+'-'+p.month+'-'+p.day+'T'+p.hour+':'+p.minute;
}
export function scheduleCandidates(value,zone){
  const match=/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(value || '');
  if(!match)return {error:'Enter a complete date and time.',choices:[]};
  const [year,month,day,hour,minute]=match.slice(1).map(Number),wall=Date.UTC(year,month-1,day,hour,minute),date=new Date(wall);
  if(year<1970 || year>9999 || date.getUTCFullYear()!==year || date.getUTCMonth()!==month-1 || date.getUTCDate()!==day || hour>23 || minute>59)return {error:'Enter a valid date and time.',choices:[]};
  try{
    const formatter=new Intl.DateTimeFormat('en-GB',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}),choices=[];
    // Current civil offsets range from -12 to +14 hours, in 15-minute units.
    for(let offset=-14*60;offset<=14*60;offset+=15){
      const instant=new Date(wall-offset*60000);
      const p=formatter.formatToParts(instant).reduce((result,part)=>{if(part.type!=='literal')result[part.type]=Number(part.value);return result;},{});
      if(p.year===year && p.month===month && p.day===day && p.hour===hour && p.minute===minute){
        const absolute=Math.abs(offset),label='UTC'+(offset>=0?'+':'−')+String(Math.floor(absolute/60)).padStart(2,'0')+':'+String(absolute%60).padStart(2,'0');
        choices.push({value:instant.toISOString(),label});
      }
    }
    choices.sort((a,b)=>a.value.localeCompare(b.value));
    return {choices,error:choices.length?'':'This local time does not exist because the clocks change. Choose another time.'};
  }catch(e){return {choices:[],error:'This timezone could not be verified. Choose a supported browser timezone before scheduling.'};}
}
