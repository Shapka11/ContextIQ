import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChartNoAxesCombined, FolderPlus, Folder, LogOut, Plus, History, X, Upload } from 'lucide-react'
import { ApiError, http } from '../api/http'
import { Brand } from '../components/layout/Brand'
import { Button } from '../components/ui/button'
import { sessionStore } from '../lib/session'
import type { GuestSession } from '../types/api'
import { Editor } from './ReviewsPage'
import { ReviewStats, CsvImport } from './ReviewStats'
import type { Product, Row } from './reviewData'
import './workspace.css'

type Account = GuestSession & {email:string}
const tabs = [
  ['Аналитика', ChartNoAxesCombined], ['История', History], ['Новый отзыв', Plus], ['Импорт CSV', Upload],
] as const

function Login({close}: {close:()=>void}) {
  const navigate = useNavigate()
  const [signup, setSignup] = useState(false)
  const login = useMutation({
    mutationFn: (body: FormData) => http<Account>('/api/accounts/' + (signup ? 'register' : 'login'),
      {method:'POST', body:JSON.stringify(Object.fromEntries(body))}),
    onSuccess: account => {sessionStore.set(account); close(); navigate('/cabinet')},
  })
  const code = login.error instanceof ApiError ? login.error.status : 0
  return <dialog className="panel auth-box" ref={el=>{if(el && !el.open) el.showModal()}} onCancel={close}>
    <button className="close" aria-label="Закрыть" onClick={close}><X size={20}/></button>
    <h2>{signup?'Создать аккаунт':'Войти в ContextIQ'}</h2>
    <p>Сохраняйте отзывы по товарам и следите за оценками покупателей.</p>
    <form onSubmit={e=>{e.preventDefault();login.mutate(new FormData(e.currentTarget))}}>
      <label>Электронная почта<input type="email" name="email" autoComplete="email" required maxLength={254}/></label>
      <label>Пароль<input type="password" autoComplete={signup?'new-password':'current-password'} name="password" placeholder="От 8 символов" required minLength={8} maxLength={128}/></label>
      {login.error && <p role="alert">{code===409?'Эта почта уже зарегистрирована':code===401?'Неверная почта или пароль':login.error.message}</p>}
      <Button disabled={login.isPending}>{signup?'Зарегистрироваться':'Войти'}</Button>
    </form>
    <button className="link" disabled={login.isPending} onClick={()=>{login.reset();setSignup(!signup)}}>{signup?'Уже есть аккаунт? Войти':'Создать аккаунт'}</button>
  </dialog>
}

export function Workspace() {
  const inCabinet = useLocation().pathname === '/cabinet'
  const [auth,setAuth]=useState(false)
  const [account,setAccount]=useState(sessionStore.get)
  const client=useQueryClient()
  useEffect(()=>{
    function refresh(){setAccount(sessionStore.get())}
    window.addEventListener('session-change',refresh)
    window.addEventListener('storage',refresh)
    return ()=>{window.removeEventListener('session-change',refresh);window.removeEventListener('storage',refresh)}
  },[])
  const logout=useMutation({mutationFn:()=>http('/api/accounts/logout',{method:'POST'}),
    onSuccess:()=>{client.clear();sessionStore.clear()}})
  if (inCabinet && !account?.email) return <Navigate to="/" replace />
  return <main className="reviews workspace">
    <header><Brand/>{account?.email?<div className="identity"><span>{account.email}</span>
      <Button variant="secondary" size="sm" onClick={()=>logout.mutate()}><LogOut size={15}/>Выйти</Button></div>:
      <Button variant="secondary" onClick={()=>setAuth(true)}>Войти</Button>}</header>
    {logout.error && <p role="alert">{logout.error.message}</p>}
    {inCabinet && account?.email ? <Cabinet key={account.userId} uid={account.userId}/> : <>
      <h1>Анализ отзыва</h1>
      <p className="reviews-intro">Определите тональность обращения и приоритет ответа.</p>
      {account?.email ? <Link className="invite" to="/cabinet"><Folder size={21}/>Личный кабинет →</Link> :
      <button className="invite" onClick={()=>setAuth(true)}><FolderPlus size={21}/>Войти, чтобы сохранять отзывы и смотреть аналитику по товарам →</button>}
      <Editor/>
    </>}
    {auth && <Login close={()=>setAuth(false)}/>}
  </main>
}

function Cabinet({uid}:{uid:string}) {
  const client=useQueryClient()
  const key='product.'+uid
  const [id,setId]=useState(localStorage.getItem(key))
  const [adding,setAdding]=useState(false)
  const [name,setName]=useState('')
  const [tab,setTab]=useState(0)
  const folders=useQuery({queryKey:['products',uid],queryFn:()=>http<Product[]>('/api/products')})
  const list=folders.data??[]
  const product=list.find(p=>p.id===id)??list[0]
  const rows=useQuery({queryKey:['rows',uid,product?.id],enabled:!!product,
    queryFn:()=>http<Row[]>('/api/products/'+product.id+'/reviews')})
  function choose(value:string){
    setId(value);localStorage.setItem(key,value);setTab(0);setAdding(false)
  }
  function saved(){
    void client.invalidateQueries({queryKey:['rows',uid,product.id]})
    void client.invalidateQueries({queryKey:['products',uid]})
  }
  const create=useMutation({
    mutationFn:()=>http<Product>('/api/products',{method:'POST',body:JSON.stringify({name:name.trim()})}),
    onSuccess:p=>{client.setQueryData(['products',uid],[...list,p]);choose(p.id);setName('');setTab(2)},
  })
  if(folders.isPending) return <p>Загружаем товары…</p>
  if(folders.error)return <p role="alert">{folders.error.message}</p>
  return <div className="cabinet">
    <aside><div className="aside-title">Мои товары<button aria-label="Добавить товар" onClick={()=>setAdding(true)}><Plus size={18}/></button></div>
      {list.map(p=><button key={p.id} className="folder" aria-pressed={p.id===product?.id} onClick={()=>choose(p.id)}>
        <Folder size={17}/><span>{p.name}</span><small>{p.count}</small></button>)}
      {!adding && product && <button className="link add" onClick={()=>setAdding(true)}><FolderPlus size={16}/>Добавить товар</button>}
    </aside>
    <section className="desk">
      {(adding || !product) && <form className="panel create" onSubmit={e=>{e.preventDefault();create.mutate()}}>
        <FolderPlus size={30}/><h2>{product?'Новая папка':'Добавьте первый товар'}</h2>
        <p>У каждого товара будет своя история отзывов и диаграммы.</p>
        <input aria-label="Название товара" value={name} onChange={e=>setName(e.target.value)} maxLength={100} placeholder="Например, беспроводные наушники" required/>
        <Button disabled={!name.trim()||create.isPending}>Создать папку</Button>
        {product && <Button variant="ghost" type="button" onClick={()=>setAdding(false)}>Отмена</Button>}
        {create.error && <p role="alert">{create.error instanceof ApiError && create.error.status===409?'Такая папка уже есть':create.error.message}</p>}
      </form>}
      {!adding && product && <div key={product.id}>
        <h1>{product.name}</h1>
        <nav>{tabs.map(([label,Icon],i)=><button key={label} aria-pressed={i===tab} onClick={()=>setTab(i)}><Icon size={16}/>{label}</button>)}</nav>
        {tab===2?<Editor productId={product.id} saved={saved}/>:tab===3?<CsvImport productId={product.id} saved={saved}/>:
          rows.error?<p role="alert">{rows.error.message}</p>:rows.isPending?<p>Загружаем отзывы…</p>:
          rows.data.length?<ReviewStats rows={rows.data} history={tab===1}/>:
          <div className="panel create"><ChartNoAxesCombined size={32}/><h2>Пока нет отзывов</h2><p>Добавьте отзыв или загрузите CSV, чтобы увидеть статистику.</p>
            <Button onClick={()=>setTab(2)}>Добавить отзыв</Button></div>}
      </div>}
    </section>
  </div>
}
