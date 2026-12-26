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
it('chính sách và năm thao tác N17',async()=>{
server.use(http.get('*/exam-policy',()=>json({hinh_thuc:'trac_nghiem',thoi_gian_lam_bai_phut:60})),http.get('*/modules',()=>json([])))
open('/courses/1/policy');await screen.findByText('Lưu chính sách');await screen.findByText('Kiểm tra CLO')
for(const t of ['Thêm','Bớt','Tách','Gộp','Đổi tên'])expect(screen.getByText(t)).toBeTruthy()
fireEvent.click(screen.getByText('Đổi tên'));expect(screen.getByRole('dialog')).toBeTruthy()})
it('ma trận kép và lý do từ chối',async()=>{
let reason=''
const matrix={status:'pending_review',rows:[]}
server.use(http.get('*/auth/me',()=>json({user:{...user,role:'hoi_dong'}})),http.get('*/matrix',()=>json({exam_matrix:matrix,bank_matrix:matrix})),http.post('*/matrix/reject',async({request})=>{reason=await request.text();return json({})}))
open('/courses/1/matrix');await screen.findByText('Mục 5 · Đề thi');screen.getByText('Mục 6 · Ngân hàng')
fireEvent.click(screen.getByText('Từ chối'));fireEvent.change(screen.getByLabelText('Lý do'),{target:{value:'Thiếu CLO'}});fireEvent.submit(screen.getByText('Gửi lý do').closest('form')!);await screen.findByText('Thao tác thành công');expect(reason).toBe('{"reason":"Thiếu CLO"}')})
