let csrf=''
export class Failure extends Error{
constructor(public code:string,message:string,public details?:unknown,public correlation?:string){super(message)}
}
export async function api(path:string,method='GET',data?:unknown,download?:string){
const headers=new Headers()
if(method!=='GET')headers.set('X-CSRF-Token',decodeURIComponent(document.cookie.match(/(?:^|; )aqbb_csrf=([^;]+)/)?.[1]||csrf))
if(data!==undefined&&!(data instanceof FormData))headers.set('Content-Type','application/json')
const r=await fetch('/api/v1'+path,{credentials:'include',method,headers,body:data instanceof FormData?data:JSON.stringify(data)}).catch(()=>{throw new Failure('NETWORK','Không thể kết nối máy chủ. Vui lòng thử lại.')})
if(download&&r.ok){const a=document.createElement('a');a.href=URL.createObjectURL(await r.blob());a.download=download;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);return true}
const b=r.status===204?null:await r.json().catch(()=>null)
if(!r.ok){
if(r.status===401&&path!='/auth/login'){csrf='';window.dispatchEvent(new Event('expired'))}
const e=b?.error
throw new Failure(e?.code||String(r.status),r.status>=500?'Máy chủ gặp lỗi. Vui lòng thử lại.':e?.code==='QUESTION_LOCKED'?'Câu hỏi đã khóa. Hãy tải lại danh sách.':e?.message||({401:'Vui lòng đăng nhập lại.',403:'Bạn không có quyền thực hiện.',422:'Kiểm tra lại dữ liệu nhập.'} as Record<number,string>)[r.status]||'Yêu cầu không thành công.',e?.details,b?.correlation_id)
}
if(b?.csrf_token)csrf=b.csrf_token
if(path==='/auth/logout')csrf=''
return b
}
