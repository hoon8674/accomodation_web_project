import { createApp } from 'vue'
import './style.css'
import App from './App.vue'
import router from './router'

// Vue 앱에 공통 화면과 페이지 이동 규칙을 연결한 뒤 index.html의 #app에 표시합니다.
createApp(App).use(router).mount('#app')
