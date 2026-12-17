import { Line, LineChart, PolarAngleAxis, PolarGrid, PolarRadiusAxis, Radar, RadarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { type Row } from './reviewData'

const hours = ['00–06', '06–12', '12–18', '18–24']
const weekdays = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']

export function ReviewTrends({ rows, score }: { rows: Row[], score: (row: Row) => number | undefined }) {
  const cells = Array.from({length: 7}, () => [0,0,0,0])
  const points = new Map<number, number[]>()
  const rated = rows.filter(row => row.result.spectrum)
  const profile = Object.keys(rated[0]?.result.spectrum??{}).map(name=>({
    name,
    value: Math.round(100 * rated.reduce((sum,row) => sum + (row.result.spectrum?.[name] ?? 0), 0) / rated.length),
  }))
  for (const row of rows) {
    const date = new Date(row.createdAt)
    cells[(date.getDay()+6)%7][Math.floor(date.getHours()/6)]++
    const stamp = date.setHours(0,0,0,0)
    const group = points.get(stamp) ?? []
    const value = score(row)
    if (value !== undefined) group.push(value)
    points.set(stamp, group)
  }
  const max = Math.max(...cells.flat(),1)
  const trend = [...points].sort(([a],[b]) => a-b).map(([time,values]) => ({
    date: new Date(time).toLocaleDateString('ru-RU'),
    value: values.length ? Number((values.reduce((a,b)=>a+b,0)/values.length).toFixed(2)) : null,
  }))
  return <>
    <section className="panel trend">
      <h2>Средняя тональность по дням</h2>
      {trend.filter(p => p.value !== null).length < 2
        ? <p>Для графика нужны оценки хотя бы за два дня.</p>
        : <ResponsiveContainer width="100%" height={190}>
          <LineChart data={trend}>
            <XAxis dataKey="date" tick={{fontSize:12}} minTickGap={30}/>
            <YAxis domain={[-3,3]} width={30} ticks={[-3,0,3]}/>
            <Tooltip contentStyle={{background:'var(--panel)',borderColor:'var(--line)'}}/>
            <Line dataKey="value" name="Балл" stroke="var(--purple)" strokeWidth={2} dot={{r:3}}/>
          </LineChart>
        </ResponsiveContainer>}
    </section>
    <section className="panel">
      <h2>Средние оценки модели</h2>
      {rated.length ? <ResponsiveContainer width="100%" height={295}>
        <RadarChart data={profile} outerRadius="52%">
          <PolarGrid stroke="var(--muted)" strokeOpacity={0.4}/>
          <PolarAngleAxis dataKey="name" tick={{fontSize:10,fill:'var(--text)'}}/>
          <PolarRadiusAxis domain={[0,100]} tick={false} axisLine={false}/><Radar dataKey="value" name="Средняя оценка, %" stroke="var(--purple)" fill="var(--purple)" fillOpacity={0.35}/>
          <Tooltip contentStyle={{background:'var(--panel)',borderColor:'var(--line)'}}/>
        </RadarChart>
      </ResponsiveContainer> : <p>Нет оценок модели</p>}
      <small>Средние оценки по текстам и расшифровкам с новой моделью. Отзывов — {rated.length}.</small>
    </section>
    <section className="panel">
      <h2>Когда добавляли отзывы</h2>
      <div className="heat"><span/>{hours.map(h=><span key={h}>{h}</span>)}</div>
      {cells.map((row,i)=><div className="heat" key={i}>
        <span>{weekdays[i]}</span>
        {row.map((v,j)=><span key={j} style={{background:'rgba(142,114,238,'+(.055+.65*v/max)+')'}}>{v||'·'}</span>)}
      </div>)}
      <small>Местное время анализа, по 6 часов</small>
    </section>
  </>
}
