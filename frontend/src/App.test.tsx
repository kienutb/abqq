import {beforeAll,afterAll,afterEach,it,expect} from 'vitest'
import {cleanup,render,screen,fireEvent} from '@testing-library/react'
import {setupServer} from 'msw/node'
import {http,HttpResponse} from 'msw'
import App from './App'
import {api} from './api/client'
const json=HttpResponse.json,user={role:'giang_vien',full_name:'Giảng viên A'}
const server=setupServer(http.get('*/auth/me',()=>json({user,csrf_token:'token'})),http.get('*/dashboard/stats',()=>json({summary:{},courses:[]})),http.get('*/health',()=>json({})),http.get('*/dashboard/courses/1/state',()=>json({})),http.get('*/syllabus/1',()=>json({ten_hoc_phan:'Tin học',is_confirmed:true})))
beforeAll(()=>{server.listen();HTMLDialogElement.prototype.showModal=function(){this.open=true};HTMLDialogElement.prototype.close=function(){this.open=false}})
afterEach(()=>{cleanup();server.resetHandlers()})
afterAll(()=>server.close())
function open(path:string){history.replaceState({},'',path);render(<App/>)}
it('đăng nhập, CSRF và cookie',async()=>{
server.use(http.post('*/auth/login',()=>json({user,csrf_token:'token'})),http.put('*/users/1',({request})=>json([request.headers.get('X-CSRF-Token'),request.credentials])))
open('/login');fireEvent.submit(screen.getByText('Đăng nhập').closest('form')!);await screen.findByText('Tổng quan học phần');expect(await api('/users/1','PUT',{})).toEqual(['token','include'])})
it('chặn quản trị với giảng viên',async()=>{open('/admin/users');await screen.findByText('Tổng quan học phần');expect(location.pathname).toBe('/')})
it('đề cương kèm BM-01 và ngân hàng đã xác nhận có đường đi tiếp',async()=>{
server.use(http.post('*/syllabus/upload',()=>json({course_id:1,bm01_import:{},bank_import:{}})))
open('/courses/new');await screen.findByText('Phân tích đề cương');for(const f of document.querySelectorAll('input[type=file]'))fireEvent.change(f,{target:{files:[new File(['abc'],'a.docx')]}})
fireEvent.submit(document.querySelector('form')!);expect((await screen.findByText('Ngân hàng')).getAttribute('href')).toBe('/courses/1/bank')})
