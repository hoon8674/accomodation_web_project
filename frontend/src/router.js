import { createRouter, createWebHashHistory } from 'vue-router'
import HomeView from './views/HomeView.vue'
import RoomsView from './views/RoomsView.vue'
import RoomDetailView from './views/RoomDetailView.vue'
import AboutView from './views/AboutView.vue'
import GuideView from './views/GuideView.vue'
import BookingView from './views/BookingView.vue'
import AdminView from './views/AdminView.vue'
import AdminCalendarSettingsView from './views/AdminCalendarSettingsView.vue'
import AdminRoomGroupsView from './views/AdminRoomGroupsView.vue'
import AdminLayoutView from './views/AdminLayoutView.vue'
import AdminBaseRatesView from './views/AdminBaseRatesView.vue'

const router = createRouter({
  // URL의 # 뒤에서 화면을 바꿉니다. GitHub Pages에 서버 라우팅 설정이 없어도 새로고침할 수 있습니다.
  history: createWebHashHistory(),
  routes: [
    { path: '/', name: 'home', component: HomeView, meta: { title: '파도담 스테이 | 바다 가까이, 나만의 쉼표' } },
    { path: '/rooms', name: 'rooms', component: RoomsView, meta: { title: '객실 안내 | 파도담 스테이' } },
    { path: '/rooms/:id', name: 'room-detail', component: RoomDetailView, meta: { title: '객실 상세 | 파도담 스테이' } },
    { path: '/about', name: 'about', component: AboutView, meta: { title: '스테이 소개 | 파도담 스테이' } },
    { path: '/guide', name: 'guide', component: GuideView, meta: { title: '이용 안내 | 파도담 스테이' } },
    { path: '/booking', name: 'booking', component: BookingView, meta: { title: '예약 안내 | 파도담 스테이' } },
    {
      path: '/admin',
      component: AdminLayoutView,
      children: [
        { path: '', name: 'admin', component: AdminView, meta: { title: '예약 관리 | 파도담 스테이' } },
        { path: 'base-rates', name: 'admin-base-rates', component: AdminBaseRatesView, meta: { title: '요금 관리 | 파도담 스테이' } },
        { path: 'pricing', name: 'admin-pricing', component: AdminCalendarSettingsView, props: { section: 'pricing' }, meta: { title: '기간 요금 관리 | 파도담 스테이' } },
        { path: 'blocks', name: 'admin-blocks', component: AdminCalendarSettingsView, props: { section: 'blocks' }, meta: { title: '예약 차단 관리 | 파도담 스테이' } },
        { path: 'room-groups', name: 'admin-room-groups', component: AdminRoomGroupsView, meta: { title: '객실 그룹 관리 | 파도담 스테이' } },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior(to, from) {
    if (from?.path.startsWith('/admin') && to.path.startsWith('/admin')) return false
    return { top: 0 }
  },
})

router.afterEach((to) => {
  // 페이지를 이동할 때 브라우저 탭 제목도 해당 화면에 맞게 바꿉니다.
  document.title = to.meta.title || '파도담 스테이'
})

export default router
