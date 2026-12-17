import {ReviewTrends} from './ReviewTrends'
import {useEffect, useRef, useState} from 'react'
import {Button} from '../components/ui/button'
import {analyze, emotionLabel, labelsForReview, emotions, tones, kinds, type Row} from './reviewData'

type Tone=keyof typeof tones
const scores:Partial<Record<Tone,number>>={very_negative:-3,negative:-2,mostly_negative:-1,neutral:0,mostly_positive:1,positive:2,very_positive:3}
const palette:Record<Tone,string>={very_positive:'#2cba8a',positive:'#75daba',mostly_positive:'#acd8a2',mixed:'#b69afa',neutral:'#8896b8',mostly_negative:'#ffd18a',negative:'#fc957d',very_negative:'#ed5975',undetermined:'#6e7087'}
const count=(items:string[])=>Object.entries(items.reduce<Record<string,number>>((acc,s)=>{acc[s]=(acc[s]??0)+1;return acc},Object.create(null))).sort((a,b)=>b[1]-a[1])
const day=(date:Date)=>date.toLocaleDateString('ru-RU')
export function Bars({entries,percent=false}:{entries:[string,number][],percent?:boolean}) {
  const max=percent?100:Math.max(...entries.map(e=>e[1]),1)
  return <div className="bars">{entries.length?entries.map(([key,n])=><div key={key}><span>{key}</span><div><i style={{width:n/max*100+'%'}}/></div><b>{n}{percent?'%':''}</b></div>):<p>Нет данных</p>}</div>
}

function exportRows(rows:Row[]){
  const quote=(s:string)=>'"'+(/^[\s]*[=+@-]/.test(s)?"'":"")+s.replaceAll('"','""')+'"'
  const data=[['text','Дата','Тональность','Эмоция','Эмоции текста','Приоритет','Тип обращения','Версия модели'],...rows.map(({result:r,createdAt,source})=>[r.text,createdAt,tones[r.sentiment],emotionLabel(r,source),r.textEmotions?.join(" · ")??"",r.priority==='high'?'Высокий':'Обычный',r.kinds.map(k=>kinds[k]).join(', '),r.modelVersion??''])]
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob(['\ufeff'+data.map(row=>row.map(quote).join(';')).join('\r\n')],{type:'text/csv;charset=utf-8'}))
  a.download='reviews.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}

export function ReviewStats({rows,history}:{rows:Row[],history:boolean}){
  const [period,setPeriod]=useState(0)
  const [tone,setTone]=useState('')
  const [emotion,setEmotion]=useState('')
  const [kind,setKind]=useState('')
  const [urgent,setUrgent]=useState(false)
  const start=new Date()
  start.setHours(0,0,0,0);start.setDate(start.getDate()-period+1)
  const available = new Set([...Object.values(emotions).slice(0,4), ...rows.flatMap(row=>Object.keys(row.result.spectrum??{}))])
  const matching=rows.filter(row=>{
    const r=row.result
    const labels=labelsForReview(row)
    return (!tone||tone===r.sentiment) && (!emotion||(labels.length?labels:['Не определена']).includes(emotion))
      && (!kind||r.kinds.some(k=>k===kind)) && (!urgent||r.priority==='high')
  })
  const previous = new Date(start)
  previous.setDate(start.getDate()-period)
  const filtered = matching.filter(row => !period || new Date(row.createdAt)>=start)
  const prior = period ? matching.filter(row => new Date(row.createdAt)>=previous && new Date(row.createdAt)<start) : []
  const results=filtered.map(r=>r.result)
  const n=results.length
  const values=results.flatMap(r=>scores[r.sentiment]??[])
  const negative=values.filter(x=>x<0).length
  const previousNegative = prior.filter(row => (scores[row.result.sentiment]??0)<0).length
  const delta = prior.length && n ? Math.round(100*(negative/n-previousNegative/prior.length)) : 0
  const distribution=count(results.map(r=>r.sentiment))
  let end=0
  const gradient=distribution.map(([k,v])=>{const from=end;end+=v/n*100;return palette[k as Tone]+' '+from+'% '+end+'%'}).join(',')
  const aspects=results.flatMap(r=>r.aspects??[])
  const problems=count(results.flatMap(r=>[...new Set(r.aspects?.filter(a=>a.sentiment==='negative'||a.sentiment==='mixed').map(a=>a.name))]))
  const daily=count(filtered.map(r=>day(new Date(r.createdAt))))
  const days=Array.from({length:7},(_,i)=>{const d=new Date();d.setDate(d.getDate()-6+i);return day(d)})
  const totals=days.map(d=>daily.find(x=>x[0]===d)?.[1]??0)
  return <>
    <div className="filters">
      <select aria-label="Период" value={period} onChange={e=>setPeriod(Number(e.target.value))}><option value={0}>Всё время</option><option value={7}>7 дней</option><option value={30}>30 дней</option><option value={90}>90 дней</option></select>
      <select aria-label="Тональность" value={tone} onChange={e=>setTone(e.target.value)}><option value="">Все оценки</option>{Object.entries(tones).map(([v,t])=><option key={v} value={v}>{t}</option>)}</select>
      <select aria-label="Эмоция" value={emotion} onChange={e=>setEmotion(e.target.value)}><option value="">Все эмоции</option><option value="Не определена">Не определена</option>{[...available].map(t=><option key={t} value={t}>{t}</option>)}</select>
      <select aria-label="Тип" value={kind} onChange={e=>setKind(e.target.value)}><option value="">Все типы</option>{Object.entries(kinds).map(([v,t])=><option key={v} value={v}>{t}</option>)}</select>
      <label><input type="checkbox" checked={urgent} onChange={e=>setUrgent(e.target.checked)}/> Срочные</label>
      <button className="link" disabled={!n} onClick={()=>exportRows(filtered)}>Скачать CSV</button>
    </div>
    {!n?<p>Нет отзывов с такими параметрами.</p>:history?<div className="history-list">{filtered.map(({result:r,id,source,createdAt})=>
      <details className="panel" key={id}><summary><small>{new Date(createdAt).toLocaleString('ru-RU')} · {source==='voice'?'Голос':'Текст'} {r.priority==='high'?'· Срочно':''}</small>
        <b style={{color:palette[r.sentiment]}}>{tones[r.sentiment]}</b><p>{r.text}</p></summary>
        <p>{r.kinds.map(k=>kinds[k]).join(' · ')} · {emotionLabel(r,source)}</p>
        {source==='voice' && r.textEmotions && <p>В расшифровке — {r.textEmotions.join(' · ') || 'Нет уверенной оценки'}</p>}
        {r.evidence?.some(item=>item.category==='possibleIrony') && <p>Возможная ирония · проверьте контекст</p>}
        <p>{r.priorityReason}</p><p>{r.cues?.join(' · ')}</p>
        {r.aspects?.map((a,i)=><p key={i}>{a.name} · {tones[a.sentiment]} — «{a.quote}»</p>)}
        <small>{r.modelVersion}</small></details>)}</div>:<>
      <div className="metrics">{[['Отзывов',n],['Средний балл',values.length?(values.reduce((a,b)=>a+b,0)/values.length).toFixed(1):'—'],['Негативных',Math.round(100*negative/n)+'%'],['Срочных',results.filter(r=>r.priority==='high').length]].map(([k,v])=><div className="panel" key={k}><small>{k}</small><strong>{v}</strong></div>)}</div>
      <p className="note">Шкала от −3 до +3. Смешанные и неопределённые оценки исключены из среднего.</p>
      {period>0 && <p className="note">{prior.length
        ? 'За предыдущие '+period+' дн. было отзывов: '+prior.length+'. Изменение доли негативных за текущий период '+(delta>0?'+':'')+delta+' п. п.'
        : 'За предыдущий период нет отзывов для сравнения.'}</p>}
      {problems.length>0 && <p className="insight">«{problems[0][0]}» — одна из самых частых тем жалоб. Доля отзывов с замечаниями по этой теме — {Math.round(problems[0][1]*100/n)}%.</p>}
      <div className="charts">
        <section className="panel"><h2>Тональность</h2><div className="ring-row">
          <div className="donut" style={{background:'conic-gradient('+gradient+')'}}><b>{n}</b></div>
          <div className="legend">{distribution.map(([k,v])=><div key={k}><i style={{background:palette[k as Tone]}}/>{tones[k as Tone]}<b>{v}</b></div>)}</div>
        </div></section>
        <section className="panel"><h2>Эмоции в отзывах</h2><Bars entries={count(filtered.flatMap(row=>labelsForReview(row).length?labelsForReview(row):['Не определена']))}/>
          <small>Один отзыв может содержать несколько эмоций.</small></section>
        <section className="panel"><h2>Отзывы за последние 7 дней</h2><div className="days">{days.map((d,i)=><div key={d}><b>{totals[i]}</b><i style={{height:Math.max(2,totals[i]*88/Math.max(1,...totals))}}/><small>{d.slice(0,5)}</small></div>)}</div></section>
        <section className="panel"><h2>Причины недовольства</h2>{problems.length?<Bars entries={problems}/>:<p>Нет явных жалоб на характеристики.</p>}</section>
        <section className="panel"><h2>Эмоции по словам</h2><Bars entries={count(results.flatMap(r=>r.cues??[]))}/></section>
        <section className="panel"><h2>Характеристики</h2>{count(aspects.map(a=>a.name)).map(([key,v])=><div className="aspect" key={key}>{key}<span>{v} упом. · {aspects.filter(a=>a.name===key&&a.sentiment==='positive').length} полож.</span></div>)}{!aspects.length&&<p>Характеристики не упоминались.</p>}</section>
        <ReviewTrends rows={filtered} score={row=>scores[row.result.sentiment]}/>
      </div>
    </>}
  </>
}

export function parseCsv(text:string){
  const delimiter=text.split(/\r?\n/,1)[0].includes(';')?';':','
  const rows:string[][]=[]
  let row:string[]=[], field='', quoted=false
  for(let i=0;i<=text.length;i++){
    const c=text[i]??'\n'
    if(c==='"'){
      if(quoted && text[i+1]==='"'){field+='"';i++}else quoted=!quoted
    }else if(!quoted && (c===delimiter||c==='\n')){
      row.push(field.trim());field=''
      if(c==='\n'){rows.push(row);row=[]}
    }else field+=c
  }
  const col=rows.shift()?.findIndex(k=>['text','отзыв','текст','review'].includes(k.toLowerCase()))??-1
  if(quoted||col<0) throw Error('Проверьте кавычки и название столбца с отзывами.')
  const list=rows.map(r=>r[col]).filter(Boolean)
  if(!list.length||list.length>20||list.some(t=>t.length>8000))throw Error('Нужно от 1 до 20 отзывов длиной до 8000 символов каждый.')
  return list
}

export function CsvImport({productId,saved}:{productId:string,saved:()=>void}){
  const [list,setList]=useState<string[]>([])
  const [done,setDone]=useState(0)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const stop=useRef(false)
  useEffect(()=>()=>{stop.current=true},[])
  async function run(){
    stop.current=false;setBusy(true);setError('')
    try{
      for(let i=done;i<list.length&&!stop.current;i++){
        await analyze(list[i],productId);setDone(i+1)
      }
    }catch(e){setError((e as Error).message)}finally{setBusy(false);saved()}
  }
  return <section className="panel create"><h2>Импорт отзывов</h2><p>CSV в UTF-8 со столбцом «Отзыв» или «text». До 20 строк за раз. Дата в истории — время анализа.</p>
    <input type="file" accept=".csv" disabled={busy} onChange={async e=>{
      const file=e.target.files?.[0];setDone(0);setList([]);setError('')
      if(!file)return
      try{if(file.size>1000000)throw Error('Файл больше 1 МБ');setList(parseCsv(await file.text()))}catch(err){setError((err as Error).message)}
    }}/>
    {!!list.length&&<p>Сохранено {done} из {list.length}</p>}
    {error&&<p role="alert">{error}</p>}
    <Button disabled={busy||done===list.length} onClick={()=>void run()}>{done?'Продолжить':'Проанализировать и сохранить'}</Button>
  </section>
}
