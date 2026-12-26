import {createContext,useContext,useState,useRef,useEffect,type ReactNode} from 'react'
import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query'
import {X} from 'lucide-react'
import {api,Failure} from './api/client'
import schema from './schema.json'
export type Row=Record<string,any>
export const S:Row=schema
export const Context=createContext<Row>({})
export const useApp=()=>useContext(Context)
export function useRead(path:string){return useQuery({queryKey:[path],enabled:!!path,queryFn:()=>api(path)})}
export function useSend(){
const client=useQueryClient(),{toast}=useApp()
return useMutation({mutationFn:({path,method='POST',data,file}:{path:string,method?:string,data?:unknown,file?:string})=>api(path,method,data,file),
onSuccess:(_,v)=>{toast(v.file?'Đã tải tệp':'Thao tác thành công');if(!v.file)client.invalidateQueries({predicate:q=>q.queryKey[0]!='/auth/me'})},
onError:(e:Failure)=>toast(e.message+(e.correlation?' · '+e.correlation:''))})
}
export function Load({q,children}:{q:Row,children:(v:any)=>ReactNode}){return q.error?<p role="alert">{q.error.message}<button onClick={()=>q.refetch()}>Thử lại</button></p>:q.isPending?<p role="status">Đang tải…</p>:children(q.data)}
export function Modal({title,close,children}:{title:string,close:()=>void,children:ReactNode}){
const ref=useRef<HTMLDialogElement>(null)
useEffect(()=>{const d=ref.current!;d.showModal();return()=>d.close()},[])
return <dialog ref={ref} role="dialog" aria-label={title} onCancel={close}><button className="float-right" aria-label="Đóng" onClick={close}><X size={16}/></button><h2>{title}</h2>{children}</dialog>}
const names:Record<string,string>={username:'Tên đăng nhập',password:'Mật khẩu',reset_password:'Mật khẩu mới',full_name:'Họ và tên',role:'Vai trò',is_active:'Đang hoạt động',user_id:'Người dùng',course_role:'Vai trò học phần',members:'Phân công',ma_hoc_phan:'Mã học phần',ten_hoc_phan:'Tên học phần',so_tin_chi:'Số tín chỉ',doi_tuong:'Đối tượng',hinh_thuc_thi:'Hình thức thi',thoi_gian_thi_phut:'Thời gian thi (phút)',clos:'Chuẩn đầu ra',modules:'Các module',ten:'Tên',noi_dung:'Nội dung',so_tiet:'Số tiết',clo_ids:'CLO',ma_kien_thuc:'Mã kiến thức',nguon_chuong:'Nguồn chương',giang_vien:'Giảng viên',hoi_dong:'Hội đồng',admin:'Quản trị viên',chu_tich:'Chủ tịch',chu_tri:'Chủ trì',bien_soan:'Biên soạn',phan_bien:'Phản biện',thu_ky:'Thư ký',uy_vien:'Ủy viên',don_vi:'Đơn vị',hoc_ham_hoc_vi:'Học hàm, học vị',trac_nghiem:'Trắc nghiệm',tu_luan:'Tự luận',van_dap:'Vấn đáp',tn_ket_hop_tl:'Trắc nghiệm kết hợp tự luận',total_courses:'Học phần',total_questions:'Câu hỏi',total_approved_questions:'Câu đã duyệt',total_matrices:'Ma trận',total_proposals:'Đề xuất',total_audits:'Nhật ký',draft:'Bản nháp',approved:'Đã duyệt',reason:'Lý do'}
export const label=(k:string)=>names[k]||k.replace(/_/g,' ')
export function Info({value:v}:{value:any}):ReactNode{
if(v==null||v==='')return '—'
if(typeof v==='boolean')return v?'Có':'Không'
if(typeof v!=='object')return <span className="whitespace-pre-wrap break-words">{typeof v==='string'&&Object.hasOwnProperty.call(names,v)?label(v):String(v)}</span>
return Object.keys(v).length?<div className="pl-3 border-l">{Object.entries(v).map(([k,x])=><div className="my-1" key={k}>{!Array.isArray(v)&&<small>{label(k)} · </small>}<Info value={x}/></div>)}</div>:'Chưa có dữ liệu'}
function resolve(p:Row):Row{return p.$ref?S[p.$ref.split('/').pop()]:p.anyOf?resolve(p.anyOf[0]):p}
export function Fields({type,value,set,options={},omit=[]}:{type:string,value:Row,set:(v:Row)=>void,options?:Row,omit?:string[]}){
return <div className="fields">{Object.entries<Row>(S[type].properties).map(([k,raw])=>{
if([...omit,'warnings','is_confirmed','nguon'].includes(k))return null
const p=resolve(raw),v=value[k]??raw.default,change=(x:any)=>set({...value,[k]:x}),required=S[type].required?.includes(k),choices=options[k]||p.enum
const sub=(x:Row,update:(v:Row)=>void,t:string)=><Fields type={t} value={x||{}} set={update} options={options}/>
if(p.type==='object'&&p.title)return <fieldset key={k} className="wide"><legend>{label(k)}</legend>{sub(v,change,p.title)}{!required&&v&&<button type="button" onClick={()=>change(null)}>Bỏ thông tin</button>}</fieldset>
if(p.type==='array'){
const a:any[]=v||[],item=resolve(p.items)
return <fieldset key={k} className="wide"><legend>{label(k)}</legend>{choices?choices.map((x:string)=><button type="button" key={x} aria-pressed={a.includes(x)} className={a.includes(x)?'primary':''} onClick={()=>change(a.includes(x)?a.filter(y=>y!==x):[...a,x])}>{x}</button>):<>{a.map((x,i)=>{const update=(y:any)=>change(a.map((z,j)=>i===j?y:z));return <section key={i}>{item.title?sub(x,update,item.title):<input value={x} onChange={e=>update(e.target.value)}/>}<button type="button" onClick={()=>change(a.filter((_,j)=>i!==j))}>Bỏ dòng</button></section>})}<button type="button" onClick={()=>change([...a,item.title?{}:''])}>Thêm {label(k)}</button></>}</fieldset>}
const numeric=['integer','number'].includes(p.type)
return <label key={k}>{label(k)}{choices?<select required={required} value={v??''} onChange={e=>change(e.target.value?(numeric?Number(e.target.value):e.target.value):undefined)}><option value="">Chọn…</option>{choices.map((x:any)=><option key={x.id??x} value={x.id??x}>{x.full_name||label(String(x))}</option>)}</select>:p.type==='boolean'?<input type="checkbox" checked={!!v} onChange={e=>change(e.target.checked)}/>:p.type==='object'?<textarea defaultValue={JSON.stringify(v)} onChange={e=>{try{change(JSON.parse(e.target.value));e.target.setCustomValidity('')}catch{e.target.setCustomValidity('Nhập đối tượng JSON hợp lệ')}}}/>:<input type={numeric?'number':k.includes('password')?'password':'text'} required={required} step={p.type==='integer'?1:'any'} min={p.minimum} max={p.maximum} value={v??''} onChange={e=>change(numeric?e.target.value===''?undefined:Number(e.target.value):e.target.value)}/>}</label>})}</div>}
export function Editor({type,initial={},path,method='PUT',done,options,omit,submit='Lưu',disabled=false}:{type:string,initial?:Row,path:string,method?:string,done?:(v:any)=>void,options?:Row,omit?:string[],submit?:string,disabled?:boolean}){
const [v,set]=useState<Row>(()=>Object.fromEntries(Object.entries(initial).filter(([k])=>k in S[type].properties))),m=useSend()
return <form onSubmit={e=>{e.preventDefault();m.mutate({path,method,data:v},{onSuccess:done})}}><fieldset disabled={disabled||m.isPending}><Fields type={type} value={v} set={set} options={options} omit={omit}/>{!disabled&&<button className="primary">{m.isPending?'Đang lưu…':submit}</button>}{m.error&&<p role="alert">{m.error.message}</p>}</fieldset></form>}
